"""Scheduled simulation: after each day's data update, run every RUNNING simulated account day by day.

A day runs only after its daily_update finished SUCCESS (otherwise fills would see a missing open and
expire wrongly); later days wait for it, so a gap never gets skipped. Days missed while the scheduler was
down are run in order on the next start (catch-up)."""
import logging
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.engine import Engine

from aqt.data.calendar import expected_trading_day
from aqt.db import session_scope
from aqt.jobs.runtime import job_run
from aqt.models import JobRun, SimAccount, SystemState
from aqt.sim import daily

log = logging.getLogger("aqt")
MAX_CATCH_UP_DAYS = 30


def _data_ready(s, d: date) -> bool:
    rows = s.scalars(select(JobRun.params).where(JobRun.job_name == "daily_update", JobRun.status == "SUCCESS")).all()
    return any((p or {}).get("date") == str(d) for p in rows)


def pending_days(s, account_id: int, today: date) -> list[date]:
    row = s.get(SystemState, f"sim_last_day:{account_id}")
    if row is not None:
        start = date.fromisoformat(row.value["date"]) + timedelta(days=1)
    else:
        acct = s.get(SimAccount, account_id)
        start = acct.started_at.date() if acct.started_at else today
    start = max(start, today - timedelta(days=MAX_CATCH_UP_DAYS))
    out, d = [], start
    while d <= today:
        if expected_trading_day(s, d):
            out.append(d)
        d += timedelta(days=1)
    return out


def run_pending(engine: Engine, today: date) -> list[dict]:
    with session_scope(engine) as s:
        accounts = list(s.scalars(select(SimAccount.id).where(SimAccount.status == "RUNNING").order_by(SimAccount.id)))
    results = []
    for aid in accounts:
        with session_scope(engine) as s:
            days = pending_days(s, aid, today)
        for d in days:
            with session_scope(engine) as s:
                if not _data_ready(s, d):
                    log.info("sim account %s: %s waits for a successful daily_update", aid, d)
                    break
            with job_run(engine, "sim_daily", {"account_id": aid, "date": str(d)}) as j:
                with session_scope(engine) as s:
                    r = daily.run_day(s, aid, d)
                j.result.update(r)
                try:  # report only, after the day's records are committed; never blocks the simulation
                    from aqt.ai.summary import summarize_day
                    from aqt.review.daily import review_day
                    with session_scope(engine) as s:
                        j.result["summary"] = summarize_day(s, aid, d)
                    with session_scope(engine) as s:
                        j.result["review"] = review_day(s, aid, d)
                    from aqt.review.period import period_ends, review_period
                    with session_scope(engine) as s:
                        for period, start, end in period_ends(s, d):
                            j.result[period.lower()] = review_period(s, aid, period, start, end)
                except Exception as e:  # noqa: BLE001
                    log.warning("summary for account %s %s not written: %s", aid, d, e)
                    j.result["summary"] = {"error": type(e).__name__}
                results.append({"account_id": aid, **r})
    return results
