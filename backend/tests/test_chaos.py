"""PHASE 7-1 chaos tests on the real scheduled path (17:45 data update -> 18:30 simulation), SYNTHETIC market.

A crashed or interrupted day, a scheduler that was down for days, a re-run of the same day and a data-source
outage must all end in exactly the books an undisturbed run produces: same fills, cash, positions and decisions,
intact hash chains, and nothing traded on days whose data was not complete."""
from datetime import datetime, time
from decimal import Decimal as D

import pytest
from sqlalchemy import func, select

from aqt.data import pipeline
from aqt.data.pit import TPE
from aqt.db import session_scope
from aqt.jobs.runtime import is_safe_mode
from aqt.models import EquitySnapshot, Fill, JobRun, Order, TradeDecision
from aqt.sim import audit, daily, jobs, ledger
from aqt.sim.settings import resolve

PLAN = daily.AccountPlan("MECHANISM_TEST", "ew_liquid_baseline", {"top_n": 3, "rebalance": "week"})


@pytest.fixture()
def market(engine, fetcher, synthetic_market):
    m = synthetic_market
    pipeline.backfill(engine, m.dates[0], m.dates[60], fetcher)
    return m


def _accounts(engine, m, n=2):
    ids = []
    with session_scope(engine) as s:
        for i in range(n):
            aid = ledger.open_account(s, f"SYNTHETIC {i}", D(3_000_000), resolve("BALANCED", stop_loss_pct="0.03"),
                                      datetime.combine(m.dates[60], time(9), tzinfo=TPE))
            daily.set_plan(s, aid, PLAN)
            ids.append(aid)
    return ids


def _book(engine, aid):
    with session_scope(engine) as s:
        fills = [(f.fill_time.astimezone(TPE).date(), f.security_id, f.side, f.quantity, f.fill_price, f.commission,
                  f.tax) for f in s.scalars(select(Fill).where(Fill.account_id == aid).order_by(Fill.id))]
        decisions = [(t.decided_at.astimezone(TPE).date(), t.action, t.security_id, t.approved)
                     for t in s.scalars(select(TradeDecision).where(TradeDecision.account_id == aid)
                                        .order_by(TradeDecision.id))]
        equity = [(e.snap_date, e.cash, e.total_equity) for e in
                  s.scalars(select(EquitySnapshot).where(EquitySnapshot.account_id == aid)
                            .order_by(EquitySnapshot.snap_date))]
        return {"fills": fills, "decisions": decisions, "equity": equity, "cash": ledger.cash_balance(s, aid)}


def _audit_ok(engine, *aids):
    with session_scope(engine) as s:
        chains = audit.verify_chains(s)
        assert all(c["ok"] for c in chains.values()), chains
        for a in aids:
            r = audit.verify_account(s, a)
            assert r["ok"], r["problems"]


def test_crash_interrupt_downtime_and_rerun_end_in_the_undisturbed_books(engine, fetcher, market, monkeypatch):
    m = market
    chaos, control = _accounts(engine, m)
    days = m.dates[61:90]
    kill_day, down = days[11], set(days[15:19])        # down: scheduler off for 4 trading days
    real_book, real_snap = ledger.book_fill, ledger.snapshot
    fired = {"crash": None, "kill": False}

    def book_fill(session, fill):                     # dies right after the account's first fill is written
        real_book(session, fill)
        if fill.account_id == chaos and fired["crash"] is None:
            fired["crash"] = fill.fill_time.astimezone(TPE).date()
            raise RuntimeError("SYNTHETIC crash in the middle of the day")

    def snapshot(session, account_id, d, *a, **k):    # docker stop arrives mid-day
        if account_id == chaos and d == kill_day and not fired["kill"]:
            fired["kill"] = True
            raise SystemExit(143)
        return real_snap(session, account_id, d, *a, **k)

    monkeypatch.setattr(ledger, "book_fill", book_fill)
    monkeypatch.setattr(ledger, "snapshot", snapshot)
    for d in days:
        pipeline.run_daily_update(engine, d, fetcher)
        if d in down:
            continue
        try:
            jobs.run_pending(engine, d)
        except (RuntimeError, SystemExit):
            jobs.run_pending(engine, d)               # the restarted scheduler picks the day up again
        jobs.run_pending(engine, d)                   # a second trigger of the same day changes nothing
    crash_day = fired["crash"]
    assert crash_day is not None and fired["kill"]

    a, b = _book(engine, chaos), _book(engine, control)
    assert a["fills"] and a["fills"] == b["fills"]
    assert a["decisions"] == b["decisions"] and a["equity"] == b["equity"] and a["cash"] == b["cash"]
    assert [e[0] for e in a["equity"]] == list(m.dates[60:90])   # every trading day from the start, down days too
    _audit_ok(engine, chaos, control)
    with session_scope(engine) as s:
        runs = s.scalars(select(JobRun).where(JobRun.job_name == "sim_daily")).all()
        assert sum(r.status == "FAILED" for r in runs) == 2 and not [r for r in runs if r.status == "RUNNING"]
        failed_days = {r.params["date"] for r in runs if r.status == "FAILED"}
        assert failed_days == {str(crash_day), str(kill_day)}


def test_data_outage_enters_safe_mode_and_the_simulation_waits_then_catches_up(engine, fetcher, router, market):
    m = market
    chaos, control = _accounts(engine, m)
    days = m.dates[61:85]
    out_day = days[6]
    for d in days:
        if d == out_day:
            router.fail["MI_INDEX"] = 500             # the exchange's daily quotes are unavailable
        pipeline.run_daily_update(engine, d, fetcher)
        router.fail.pop("MI_INDEX", None)
        if d == out_day:
            assert is_safe_mode(engine)
            jobs.run_pending(engine, d)
            with session_scope(engine) as s:          # nothing ran for that day or after it
                assert not s.scalar(select(func.count()).select_from(EquitySnapshot)
                                    .where(EquitySnapshot.snap_date >= out_day))
            continue
        jobs.run_pending(engine, d)
        if d == days[7]:
            with session_scope(engine) as s:          # the next day's data is fine, but the gap still blocks
                assert not s.scalar(select(func.count()).select_from(EquitySnapshot)
                                    .where(EquitySnapshot.snap_date >= out_day))
            pipeline.run_daily_update(engine, out_day, fetcher)   # operator re-runs the missing day
            assert not is_safe_mode(engine)             # complete data again: safe mode is lifted
            jobs.run_pending(engine, d)               # catch-up in order: out_day, then days[7]
    a, b = _book(engine, chaos), _book(engine, control)
    assert a == b and [e[0] for e in a["equity"]] == list(m.dates[60:85])
    _audit_ok(engine, chaos, control)


def test_safe_mode_refuses_new_positions_but_still_lets_stops_exit(engine, fetcher, market):
    from aqt.jobs.runtime import enter_safe_mode
    m = market
    (aid,) = _accounts(engine, m, 1)
    days = m.dates[61:90]
    for d in days[:10]:
        pipeline.run_daily_update(engine, d, fetcher, manage_safe_mode=False)
        jobs.run_pending(engine, d)
    with session_scope(engine) as s:
        n_buy = s.scalar(select(func.count()).select_from(Order).where(Order.account_id == aid, Order.side == "BUY"))
    assert n_buy > 0
    enter_safe_mode(engine, "SYNTHETIC outage")
    for d in days[10:]:
        pipeline.run_daily_update(engine, d, fetcher, manage_safe_mode=False)
        jobs.run_pending(engine, d)
    with session_scope(engine) as s:
        later = s.scalars(select(Order).join(TradeDecision, TradeDecision.id == Order.decision_id).where(
            Order.account_id == aid, TradeDecision.decided_at >= datetime.combine(days[10], time(0), tzinfo=TPE))).all()
        assert not [o for o in later if o.side == "BUY"]
        refused = s.scalars(select(TradeDecision).where(TradeDecision.account_id == aid,
                                                        TradeDecision.action == "BUY",
                                                        TradeDecision.approved.is_(False))).all()
        assert refused and all("safe" in str(t.risk_check).lower() for t in refused)
    _audit_ok(engine, aid)


def test_audit_detects_a_broken_cash_ledger(engine, fetcher, market):
    """The audit is not a rubber stamp: a balance edited behind the triggers is reported."""
    from sqlalchemy import text
    m = market
    (aid,) = _accounts(engine, m, 1)
    for d in m.dates[61:70]:
        pipeline.run_daily_update(engine, d, fetcher)
        jobs.run_pending(engine, d)
    _audit_ok(engine, aid)
    with engine.begin() as c:                         # a superuser bypassing the append-only triggers
        c.execute(text("ALTER TABLE cash_ledger DISABLE TRIGGER USER"))
        c.execute(text("UPDATE cash_ledger SET balance_after = balance_after + 1 "
                       "WHERE id = (SELECT max(id) FROM cash_ledger)"))
        c.execute(text("ALTER TABLE cash_ledger ENABLE TRIGGER USER"))
    with session_scope(engine) as s:
        assert not audit.verify_chains(s)["cash_ledger"]["ok"]
        assert not audit.verify_account(s, aid)["ok"]


def test_sim_audit_cli_reports_ok_and_exits_nonzero_on_a_problem(engine, fetcher, market, monkeypatch, capsys):
    import json
    from sqlalchemy import text
    from aqt import cli
    m = market
    (aid,) = _accounts(engine, m, 1)
    for d in m.dates[61:66]:
        pipeline.run_daily_update(engine, d, fetcher)
        jobs.run_pending(engine, d)
    cli.main(["sim-audit"])
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] and out["accounts"][0]["account_id"] == aid
    with engine.begin() as c:
        c.execute(text("ALTER TABLE trade_decisions DISABLE TRIGGER USER"))
        c.execute(text("UPDATE trade_decisions SET reasoning = 'edited' WHERE id = (SELECT min(id) FROM trade_decisions)"))
        c.execute(text("ALTER TABLE trade_decisions ENABLE TRIGGER USER"))
    with pytest.raises(SystemExit) as e:
        cli.main(["sim-audit"])
    assert e.value.code == 1 and not json.loads(capsys.readouterr().out)["chains"]["trade_decisions"]["ok"]
