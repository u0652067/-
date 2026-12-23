"""PHASE 3-4: one simulated trading day, end to end on the SYNTHETIC market (seeded factory).
Checks: decisions before orders, waiting without a promoted strategy, safe mode, settings changing
behaviour end to end, conservation, and that a mechanism-test account is labelled as not evidence."""
from datetime import datetime, time
from decimal import Decimal as D

import pytest
from sqlalchemy import func, select

from aqt.data import pipeline
from aqt.data.pit import TPE
from aqt.db import session_scope
from aqt.jobs.runtime import set_state
from aqt.models import ClosedTrade, EquitySnapshot, Order, OrderEvent, Position, TradeDecision
from aqt.sim import daily, ledger
from aqt.sim.settings import resolve

BASE = daily.AccountPlan("MECHANISM_TEST", "ew_liquid_baseline", {"top_n": 3, "rebalance": "week"})


@pytest.fixture()
def market(engine, fetcher, synthetic_market):
    m = synthetic_market
    pipeline.backfill(engine, m.dates[0], m.dates[-1], fetcher)
    return m


def _account(engine, m, plan=BASE, capital=3_000_000, **settings):
    with session_scope(engine) as s:
        aid = ledger.open_account(s, "SYNTHETIC", D(capital), resolve("BALANCED", **settings),
                                  datetime.combine(m.dates[60], time(9), tzinfo=TPE))
        daily.set_plan(s, aid, plan)
        return aid


def _run(engine, aid, days):
    out = []
    for d in days:
        with session_scope(engine) as s:
            out.append(daily.run_day(s, aid, d))
    return out


def test_mechanism_account_trades_and_every_order_has_its_decision_first(engine, market):
    m = market
    aid = _account(engine, m)
    res = _run(engine, aid, m.dates[61:80])
    assert sum(r["fills"] for r in res) > 0 and sum(r["orders"] for r in res) > 0
    with session_scope(engine) as s:
        for o in s.scalars(select(Order).where(Order.account_id == aid)):
            td = s.get(TradeDecision, o.decision_id)
            assert td is not None and td.approved and td.action == o.side and td.security_id == o.security_id
            new = s.scalar(select(OrderEvent).where(OrderEvent.order_id == o.id, OrderEvent.event_type == "NEW"))
            assert new.id and td.decided_at == new.event_time            # the decision is the order's origin
            assert td.analyst_inputs["plan"]["purpose"] == "MECHANISM_TEST"
        skip = s.scalars(select(TradeDecision).where(TradeDecision.account_id == aid,
                                                     TradeDecision.action == "SKIP")).all()
        assert skip and all("not evidence" in (r.reasoning or "") or "opportunity" in r.reasoning for r in skip)
        # conservation on every snapshotted day
        for snap in s.scalars(select(EquitySnapshot).where(EquitySnapshot.account_id == aid)):
            lhs = D(snap.cash) + D(snap.market_value)
            assert abs(lhs - (D(3_000_000) + D(snap.realized_pnl) + D(snap.unrealized_pnl))) <= 5


def test_official_account_without_a_promoted_strategy_waits(engine, market):
    m = market
    aid = _account(engine, m, daily.AccountPlan("OFFICIAL", "ma_trend_momentum", {"top_n": 3}))
    res = _run(engine, aid, m.dates[61:66])
    assert all(r["orders"] == 0 and "waiting" in r["skipped"] for r in res)
    with session_scope(engine) as s:
        assert s.scalar(select(func.count()).select_from(Order).where(Order.account_id == aid)) == 0
        assert s.scalar(select(func.count()).select_from(TradeDecision).where(TradeDecision.account_id == aid)) == 5


def test_safe_mode_blocks_new_positions(engine, market):
    m = market
    set_state(engine, "safe_mode", {"on": True, "reason": "SYNTHETIC data gap"})
    try:
        aid = _account(engine, m)
        res = _run(engine, aid, m.dates[61:66])
    finally:
        set_state(engine, "safe_mode", {"on": False})
    with session_scope(engine) as s:
        assert s.scalar(select(func.count()).select_from(Order).where(
            Order.account_id == aid, Order.side == "BUY", Order.status != "REJECTED")) == 0
        rejected = s.scalars(select(TradeDecision.risk_check).where(TradeDecision.account_id == aid,
                                                                     TradeDecision.action == "BUY")).all()
        assert rejected and all(r["verdict"]["rule"] == "safe_mode" for r in rejected)


def test_max_positions_setting_changes_the_portfolio_end_to_end(engine, market):
    m = market
    one = _account(engine, m, max_positions=1, position_size_pct="0.30")
    three = _account(engine, m, max_positions=3, position_size_pct="0.30")
    _run(engine, one, m.dates[61:70])
    _run(engine, three, m.dates[61:70])
    with session_scope(engine) as s:
        n = lambda a: s.scalar(select(func.count()).select_from(Position).where(Position.account_id == a))  # noqa
        assert n(one) == 1 and n(three) >= 2


def test_stop_loss_setting_produces_stop_exits(engine, market):
    m = market
    tight = _account(engine, m, stop_loss_pct="0.01", take_profit_pct="0.01")
    _run(engine, tight, m.dates[61:90])
    with session_scope(engine) as s:
        reasons = set(s.scalars(select(ClosedTrade.exit_reason).where(ClosedTrade.account_id == tight)))
        assert reasons & {"STOP", "TARGET"}


def test_weekend_is_skipped(engine, market):
    from datetime import timedelta
    m = market
    aid = _account(engine, m)
    sat = next(m.dates[61] + timedelta(days=i) for i in range(7) if (m.dates[61] + timedelta(days=i)).weekday() == 5)
    with session_scope(engine) as s:
        assert daily.run_day(s, aid, sat)["skipped"] == "not a trading day"


# ------------------------------------------------------------------ scheduled job and report
def _data_done(engine, days):
    from aqt.models import JobRun
    from aqt.models.base import utcnow
    with session_scope(engine) as s:
        for d in days:
            s.add(JobRun(job_name="daily_update", status="SUCCESS", params={"date": str(d)}, started_at=utcnow(),
                         finished_at=utcnow(), result={"note": "SYNTHETIC"}))


def test_scheduled_run_waits_for_the_data_and_catches_up_in_order(engine, market):
    from aqt.sim.jobs import run_pending
    m = market
    aid = _account(engine, m)
    from sqlalchemy import text
    with engine.begin() as c:                                   # SYNTHETIC: pretend days 63+ have not been updated
        c.execute(text("DELETE FROM job_runs WHERE job_name='daily_update' AND params->>'date' >= :d"),
                  {"d": str(m.dates[63])})
    r = run_pending(engine, m.dates[66])
    assert [x["date"] for x in r] == [str(d) for d in m.dates[60:63]]  # stops at the first day without data
    assert run_pending(engine, m.dates[66]) == []               # nothing new: idempotent
    _data_done(engine, m.dates[63:67])
    r = run_pending(engine, m.dates[66])
    assert [x["date"] for x in r] == [str(d) for d in m.dates[63:67]]


def test_status_reports_performance_net_of_costs_from_closed_trades_only(engine, market):
    from aqt.sim.report import status
    m = market
    aid = _account(engine, m, stop_loss_pct="0.01", take_profit_pct="0.01")
    _run(engine, aid, m.dates[61:90])
    with session_scope(engine) as s:
        (a,) = [x for x in status(s) if x["account_id"] == aid]
        n = s.scalar(select(func.count()).select_from(ClosedTrade).where(ClosedTrade.account_id == aid))
    p = a["performance"]
    assert a["mode"] == "SIMULATION" and a["purpose"] == "MECHANISM_TEST" and p["net_of_costs"]
    assert p["closed_trades"] == n and n > 0 and 0 <= p["win_rate"] <= 1 and p["costs_total"] > 0


def test_cli_opens_a_simulated_account_and_reports_it(engine, market, monkeypatch, capsys):
    import json
    from aqt import cli
    monkeypatch.setattr("aqt.db.get_engine", lambda *a, **k: engine)
    cli.main(["sim-open", "--name", "SYNTHETIC-CLI", "--capital", "1000000", "--purpose", "MECHANISM_TEST",
              "--strategy", "ew_liquid_baseline", "--start", str(market.dates[61])])
    opened = json.loads(capsys.readouterr().out)
    assert opened["mode"] == "SIMULATION"
    cli.main(["sim-status"])
    rows = json.loads(capsys.readouterr().out)
    assert any(r["account_id"] == opened["account_id"] and r["cash"] == 1_000_000 for r in rows)


def test_read_only_api_shows_accounts_equity_decisions_and_trades(engine, market):
    from fastapi.testclient import TestClient
    from aqt.api.main import app, db
    m = market
    aid = _account(engine, m, stop_loss_pct="0.01", take_profit_pct="0.01")
    _run(engine, aid, m.dates[61:75])

    def _db():
        with session_scope(engine) as s:
            yield s
    app.dependency_overrides[db] = _db
    try:
        c = TestClient(app)
        acc = c.get("/api/sim/accounts").json()
        assert "SIMULATION ONLY" in acc["note"] and any(a["account_id"] == aid for a in acc["data"])
        eq = c.get(f"/api/sim/accounts/{aid}/equity").json()["data"]
        assert len(eq) == 14
        dec = c.get(f"/api/sim/accounts/{aid}/decisions").json()["data"]
        assert dec and all(d["row_hash"] for d in dec)
        tr = c.get(f"/api/sim/accounts/{aid}/trades").json()
        assert tr["fills"] and all(f["price_source"] == "DAILY_OPEN" for f in tr["fills"])
        assert c.get("/api/sim/accounts/999999/equity").status_code == 404
        assert c.post("/api/sim/accounts", json={"name": "x", "capital": "1"}).status_code == 403  # no write token
    finally:
        app.dependency_overrides.clear()
