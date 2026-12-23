"""PHASE 7-2: the scheduler's own job functions driven through 39 consecutive trading days with a moved clock,
SYNTHETIC market, faults injected from a fixed seed, and no operator action at any point.

Daily order (as in build_scheduler): 17:45 daily_eod -> 18:10 scan -> 18:30 sim_daily -> 22:15 late_datasets;
Saturday 09:00 evolve. Faults: the quote source fails at 17:45 on some days (recovered by the 22:15 re-run),
the simulation crashes on some days (recovered by the next day's catch-up). The run must end with every trading
day simulated for every account, the faulted account identical to its undisturbed twin, intact hash chains and
books, no job left RUNNING, and the PHASE 6 loop (reviews, proposals, a tested proposal) having run by itself."""
import json
import random
from datetime import datetime, time, timedelta
from decimal import Decimal as D

import httpx
import pytest
from sqlalchemy import func, select

from aqt.data import pipeline
from aqt.data.http import Fetcher
from aqt.data.pit import TPE
from aqt.db import session_scope
from aqt.jobs import scheduler
from aqt.models import EquitySnapshot, JobRun, ResearchProposal, Review
from aqt.sim import audit, daily, ledger
from aqt.sim.settings import resolve


class Clock:
    t = datetime(2024, 1, 1, tzinfo=TPE)


class FrozenDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return Clock.t if tz is None else Clock.t.astimezone(tz)


def _open(engine, m, name, plan, **st):
    with session_scope(engine) as s:
        aid = ledger.open_account(s, name, D(3_000_000), resolve("BALANCED", **st),
                                  datetime.combine(m.dates[60], time(9), tzinfo=TPE))
        daily.set_plan(s, aid, plan)
        return aid


def test_39_trading_days_of_scheduled_jobs_with_faults_and_no_operator(engine, router, synthetic_market, monkeypatch):
    m = synthetic_market
    make_fetcher = lambda *a, **k: Fetcher(engine, transport=httpx.MockTransport(router), sleep=lambda s: None)  # noqa: E731
    f0 = make_fetcher()
    pipeline.backfill(engine, m.dates[0], m.dates[60], f0)
    f0.close()
    from aqt.jobs.runtime import set_state                       # what integrity-check records in production
    set_state(engine, "data_readiness", {"technical_backtest_ready": True, "fundamental_backtest_ready": False,
                                         "coverage_complete": True, "quality_status": "REVIEWED_WITH_EXCLUSIONS",
                                         "window": "2019-01-01..2099-12-31"})
    monkeypatch.setattr(pipeline, "Fetcher", make_fetcher)       # the jobs build their own fetcher, as in production
    monkeypatch.setattr(scheduler, "get_engine", lambda: engine)
    monkeypatch.setattr(scheduler, "datetime", FrozenDateTime)
    ew = daily.AccountPlan("MECHANISM_TEST", "ew_liquid_baseline", {"top_n": 3, "rebalance": "week"})
    faulted = _open(engine, m, "SYNTHETIC faulted", ew, stop_loss_pct="0.03")
    twin = _open(engine, m, "SYNTHETIC twin", ew, stop_loss_pct="0.03")
    scored = _open(engine, m, "SYNTHETIC score", daily.AccountPlan("MECHANISM_TEST", "score_rank_v1", {"top_n": 3}),
                   stop_loss_pct="0.02", take_profit_pct="0.03")

    rnd = random.Random(20261224)
    days = m.dates[61:100]
    quote_fail = set(rnd.sample(days[:-1], 4))                    # never the last day: 22:15 recovers the others
    sim_crash = set(rnd.sample([d for d in days[:-1] if d not in quote_fail], 3))
    real_run_day = daily.run_day
    crashed: list = []

    def run_day(session, account_id, d, *a, **k):
        if account_id == faulted and d in sim_crash and d not in crashed:
            crashed.append(d)
            raise RuntimeError("SYNTHETIC crash")
        return real_run_day(session, account_id, d, *a, **k)
    monkeypatch.setattr(daily, "run_day", run_day)

    def at(d, hh, mm, job):
        Clock.t = datetime.combine(d, time(hh, mm), tzinfo=TPE)
        try:
            job()
        except Exception:                                          # APScheduler logs it and keeps running
            pass

    safe_mode_days = []
    cal = m.dates[61]
    while cal <= days[-1]:
        if cal in days:
            if cal in quote_fail:
                router.fail["MI_INDEX"] = 500
            at(cal, 17, 45, scheduler.job_daily_eod)
            router.fail.pop("MI_INDEX", None)
            with session_scope(engine) as s:
                from aqt.sim.daily import safe_mode_on
                if safe_mode_on(s):
                    safe_mode_days.append(cal)
            at(cal, 18, 10, scheduler.job_scan)
            at(cal, 18, 30, scheduler.job_sim_daily)
            at(cal, 22, 15, scheduler.job_late_datasets)
        if cal.weekday() == 5:
            at(cal, 9, 0, scheduler.job_evolve)
        cal += timedelta(days=1)
    Clock.t = datetime.combine(days[-1] + timedelta(days=1), time(18, 30), tzinfo=TPE)
    scheduler.job_sim_daily()                                      # the next evening's run catches up the last day

    with session_scope(engine) as s:
        snaps = {a: [e.snap_date for e in s.scalars(select(EquitySnapshot).where(EquitySnapshot.account_id == a)
                                                    .order_by(EquitySnapshot.snap_date))]
                 for a in (faulted, twin, scored)}
        chains = audit.verify_chains(s)
        books = {a: audit.verify_account(s, a) for a in (faulted, twin, scored)}
        jobs_ = s.execute(select(JobRun.job_name, JobRun.status, func.count()).group_by(JobRun.job_name, JobRun.status)
                          ).all()
        from aqt.models import ScanRun
        scans = {r.scan_date: r.universe_count for r in s.scalars(select(ScanRun))}
        reviews = dict(s.execute(select(Review.period_type, func.count()).group_by(Review.period_type)).all())
        props = dict(s.execute(select(ResearchProposal.status, func.count()).group_by(ResearchProposal.status)).all())
        twin_eq = [(e.snap_date, e.cash, e.total_equity) for e in s.scalars(
            select(EquitySnapshot).where(EquitySnapshot.account_id == twin).order_by(EquitySnapshot.snap_date))]
        faulted_eq = [(e.snap_date, e.cash, e.total_equity) for e in s.scalars(
            select(EquitySnapshot).where(EquitySnapshot.account_id == faulted).order_by(EquitySnapshot.snap_date))]

    summary = {"trading_days": len(days), "quote_failures": sorted(map(str, quote_fail)),
               "sim_crashes": sorted(map(str, crashed)), "safe_mode_days": sorted(map(str, safe_mode_days)),
               "jobs": sorted([list(map(str, r)) for r in jobs_]),
               "scan_universe_on_fault_days": {str(d): scans.get(d) for d in sorted(quote_fail)}, "reviews": reviews, "proposals": props,
               "chains_ok": all(c["ok"] for c in chains.values()),
               "books": {a: {"ok": b["ok"], "fills": b["fills"], "cash": b["cash"]} for a, b in books.items()},
               "final_equity": {"faulted": str(faulted_eq[-1][2]), "twin": str(twin_eq[-1][2])}}
    print("LONGRUN", json.dumps(summary, ensure_ascii=False, default=str))

    expected = list(m.dates[60:100])
    assert all(snaps[a] == expected for a in snaps), {a: len(v) for a, v in snaps.items()}
    assert faulted_eq == twin_eq                                   # faults changed nothing in the books
    assert len(crashed) == 3 and set(safe_mode_days) == quote_fail
    assert summary["chains_ok"] and all(b["ok"] for b in books.values()), books
    assert not [r for r in jobs_ if r[1] == "RUNNING"]
    assert sorted(scans) == list(days)                             # one scan per trading day, failed days included
    normal = [n for d, n in scans.items() if d not in quote_fail]
    assert min(scans[d] for d in quote_fail) >= min(normal)        # never frozen on the incomplete 17:45 data
    assert reviews.get("DAILY", 0) >= len(days) and reviews.get("WEEKLY", 0) >= 5
    assert books[faulted]["fills"] > 0 and books[scored]["fills"] > 0
    assert not [r for r in jobs_ if r[0] == "evolve" and r[1] == "FAILED"]
    assert sum(n for st, n in props.items() if st in ("ACCEPTED", "REJECTED")) >= 1   # the loop ran by itself
