"""SYNTHETIC data for the website end-to-end test (frontend/e2e). Not part of the normal suite: runs only with
AQT_WEB_E2E_SEED=1, against the database in AQT_TEST_DATABASE_URL (use a separate one, e.g. aqt_web_e2e).
It leaves the data in place so the real API and the website can be started on top of it."""
import json
import os
from datetime import datetime, time
from decimal import Decimal as D

import pytest

from aqt.data import pipeline
from aqt.data.pit import TPE
from aqt.db import session_scope
from aqt.jobs.runtime import set_state

pytestmark = pytest.mark.skipif(not os.environ.get("AQT_WEB_E2E_SEED"), reason="seed for the website E2E only")


def test_seed_website_e2e_data(engine, fetcher, synthetic_market):
    from aqt.models import JobRun
    from aqt.research.engine import BacktestConfig
    from aqt.research.evaluation import run_and_save
    from aqt.scan import run as scan_run
    from aqt.sim import daily, jobs, ledger
    from aqt.sim.settings import resolve
    m = synthetic_market
    pipeline.backfill(engine, m.dates[0], m.dates[-1], fetcher)
    set_state(engine, "data_readiness", {"technical_backtest_ready": True, "fundamental_backtest_ready": False,
                                         "coverage_complete": True, "quality_status": "REVIEWED_WITH_EXCLUSIONS",
                                         "window": "2019-01-01..2099-12-31"})
    with session_scope(engine) as s:
        run_and_save(s, "ma_trend_momentum", {"top_n": 3, "lookback": 10, "rebalance": "week"},
                     BacktestConfig(m.dates[61], m.dates[-1], initial_cash=5_000_000, markets=("TWSE",)), "IN_SAMPLE")
        aid = ledger.open_account(s, "SYNTHETIC 機制測試", D(3_000_000),
                                  resolve("BALANCED", position_size_pct="0.30", stop_loss_pct="0.02", take_profit_pct="0.03"),
                                  datetime.combine(m.dates[70], time(9), tzinfo=TPE))
        daily.set_plan(s, aid, daily.AccountPlan("MECHANISM_TEST", "score_rank_v1", {"top_n": 3}))
        for d in m.dates[70:]:
            scan_run.scan(s, d)
            if not s.query(JobRun).filter(JobRun.job_name == "daily_update", JobRun.status == "SUCCESS",
                                          JobRun.params["date"].astext == str(d)).count():
                s.add(JobRun(job_name="daily_update", status="SUCCESS", params={"date": str(d)},
                             started_at=datetime.now(TPE), finished_at=datetime.now(TPE)))
    for d in m.dates[70:]:
        jobs.run_pending(engine, d)
    # PHASE 6: the daily/period reviews ran inside run_pending; test one proposal through every gate
    from aqt.review.evolve import evolve_pending
    with session_scope(engine) as s:
        evolve_pending(s, m.dates[-1], years=1, limit=1)
    print("SEEDED", json.dumps({"account_id": aid, "last_day": str(m.dates[-1])}))
