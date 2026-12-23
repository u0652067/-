"""PHASE 4-1: market regime and technical scores. SYNTHETIC market (seeded factory) and hand-built frames."""
from datetime import date, datetime, time, timedelta
from decimal import Decimal as D

import pandas as pd
import pytest
from sqlalchemy import select, update

from aqt.data import pipeline
from aqt.data.pit import TPE
from aqt.db import session_scope
from aqt.models import DailyPrice, MarketRegime, ScanRun, StockScore
from aqt.scan import run as scan_run
from aqt.scan.score import raw_factors, scores


def _hist(series: dict[int, list[float]], vols=None):
    d0 = date(2024, 1, 1)
    rows = []
    for sid, closes in series.items():
        for i, c in enumerate(closes):
            rows.append({"sid": sid, "d": d0 + timedelta(days=i), "adj_close": c,
                         "volume": (vols or {}).get(sid, [1000] * len(closes))[i]})
    return pd.DataFrame(rows), d0 + timedelta(days=len(next(iter(series.values()))) - 1)


def test_scores_rank_trend_momentum_and_calm_higher():
    up = [100 + i for i in range(70)]
    flat = [100.0] * 70
    down = [170 - i for i in range(70)]
    h, as_of = _hist({1: up, 2: flat, 3: down})
    sc = scores(raw_factors(h, as_of))
    assert list(sc.sid) == [1, 2, 3] and list(sc["rank"]) == [1, 2, 3]
    assert sc.set_index("sid").loc[2, "risk"] == 100.0           # flat line: lowest volatility


def test_short_history_or_no_bar_today_is_not_scored():
    h, as_of = _hist({1: [100.0] * 70, 2: [100.0] * 30})
    assert list(raw_factors(h, as_of).sid) == [1]
    assert raw_factors(h, as_of + timedelta(days=1)).empty


def test_ties_are_deterministic():
    h, as_of = _hist({5: [100.0] * 70, 4: [100.0] * 70})
    assert list(scores(raw_factors(h, as_of)).sid) == [4, 5]


@pytest.fixture()
def market(engine, fetcher, synthetic_market):
    m = synthetic_market
    pipeline.backfill(engine, m.dates[0], m.dates[-1], fetcher)
    return m


def test_scan_writes_scores_for_the_universe_once_per_day(engine, market):
    m = market
    d = m.dates[80]
    with session_scope(engine) as s:
        r = scan_run.scan(s, d)
        assert not r["existing"] and r["scored"] > 0
        assert scan_run.scan(s, d)["existing"]                     # idempotent
    with session_scope(engine) as s:
        run = s.scalar(select(ScanRun).where(ScanRun.scan_date == d))
        rows = s.scalars(select(StockScore).where(StockScore.scan_run_id == run.id).order_by(StockScore.rank)).all()
        assert [x.rank for x in rows] == list(range(1, len(rows) + 1)) and run.universe_count == len(rows)
        assert all(x.chip is None and x.fundamental is None for x in rows)   # not ready: never used
        assert s.get(MarketRegime, d) is not None


def test_scan_scores_do_not_change_when_later_data_changes(engine, market):
    from aqt.research.dataview import DataView
    m = market
    d = m.dates[80]
    with session_scope(engine) as s:
        r = scan_run.scan(s, d)
        base = {x.security_id: x.total for x in
                s.scalars(select(StockScore).where(StockScore.scan_run_id == r["scan_run_id"]))}
    with session_scope(engine) as s:                                   # the future changes ...
        s.execute(update(DailyPrice).where(DailyPrice.trade_date > d).values(close=DailyPrice.close * 3))
    with session_scope(engine) as s:                                   # ... day-d scores do not
        v = DataView(s, d)
        again = scores(raw_factors(v.history(list(v.universe().eligible), 65), d)).set_index("sid")["total"]
    assert again.to_dict() == pytest.approx(base)


def test_cli_scan_and_api_latest(engine, market, monkeypatch, capsys):
    import json
    from fastapi.testclient import TestClient
    from aqt import cli
    from aqt.api.main import app, db
    monkeypatch.setattr("aqt.db.get_engine", lambda *a, **k: engine)
    cli.main(["scan", "--date", str(market.dates[85])])
    assert json.loads(capsys.readouterr().out)["scored"] > 0

    def _db():
        with session_scope(engine) as s:
            yield s
    app.dependency_overrides[db] = _db
    try:
        r = TestClient(app).get("/api/scan/latest?limit=5").json()
    finally:
        app.dependency_overrides.clear()
    assert r["scan_date"] == str(market.dates[85]) and [x["rank"] for x in r["data"]] == [1, 2, 3, 4, 5]
    assert "not a probability" in r["note"]


# ------------------------------------------------------------------ PHASE 4-2: score validation
def test_scan_score_is_validated_with_the_factor_study_machinery(engine, market):
    from aqt.research import factors as fm
    from aqt.research.dataview import DataView
    m = market
    with session_scope(engine) as s:
        d = m.dates[80]
        v = DataView(s, d)
        table = fm.factor_table(v, v.universe().eligible).set_index("sid")["score_tech_v1"].dropna()
        r = scan_run.scan(s, d)
        stored = {x.security_id: x.total for x in
                  s.scalars(select(StockScore).where(StockScore.scan_run_id == r["scan_run_id"]))}
        assert table.to_dict() == pytest.approx(stored)              # the study tests exactly what the scan ranks
        cfg = fm.StudyConfig(m.dates[65], m.dates[90], horizon=5, step=5, min_names=3, quantiles=3,
                             factors=("score_tech_v1", "mom_20"))
        res = fm.run_study(s, cfg)
        mt = fm.multiple_testing(res)
    assert res["score_tech_v1"]["overall"]["dates"] > 0 and mt["family_size"] == 2
    label = fm.evidence_label(res["score_tech_v1"], mt["factors"].get("score_tech_v1", {}).get("holm_p"))
    assert "effective" not in label.lower() or "not" in label.lower()     # never a claim of effectiveness


# ------------------------------------------------------------------ PHASE 4-3: score strategy candidate
def test_score_rank_strategy_matches_the_scan_and_runs_in_backtest_and_simulation(engine, market):
    from aqt.jobs.runtime import set_state
    from aqt.research.dataview import DataView
    from aqt.research.engine import BacktestConfig, run_backtest
    from aqt.research.promotion import ORDER
    from aqt.research.strategies import make
    from aqt.sim import daily, ledger
    from aqt.sim.settings import resolve
    m = market
    set_state(engine, "data_readiness", {"technical_backtest_ready": True, "fundamental_backtest_ready": False,
                                         "coverage_complete": True, "quality_status": "REVIEWED_WITH_EXCLUSIONS",
                                         "window": "2019-01-01..2099-12-31"})
    strat = make("score_rank_v1", top_n=3)
    with session_scope(engine) as s:
        d = m.dates[80]
        r = scan_run.scan(s, d)
        top3 = sorted(x.security_id for x in s.scalars(select(StockScore).where(
            StockScore.scan_run_id == r["scan_run_id"], StockScore.rank <= 3)))
        assert sorted(strat.target_weights(DataView(s, d), {})) == top3
        res = run_backtest(s, strat, BacktestConfig(m.dates[61], m.dates[-1], initial_cash=3_000_000))
        assert res.fills and res.metrics["net_of_costs"]
    with session_scope(engine) as s:
        aid = ledger.open_account(s, "SYNTHETIC", D(3_000_000), resolve("BALANCED", position_size_pct="0.30"),
                                  datetime.combine(m.dates[61], time(9), tzinfo=TPE))
        daily.set_plan(s, aid, daily.AccountPlan("MECHANISM_TEST", "score_rank_v1", {"top_n": 3}))
    for d in m.dates[61:70]:
        with session_scope(engine) as s:
            daily.run_day(s, aid, d)
    with session_scope(engine) as s:
        from aqt.models import Position
        assert s.scalars(select(Position).where(Position.account_id == aid)).all()
    assert "WF_REVIEWED" in ORDER                                     # the gate an OFFICIAL account requires


# ------------------------------------------------------------------ PHASE 4-5: one full simulated day, end to end
def test_phase4_end_to_end_scan_decide_fill_summarize_and_show(engine, market, monkeypatch):
    """Scheduler path: scan -> score strategy decides on the close -> next open fills -> summary -> read API.
    No API key: the summary is the code fallback, and no Claude call is made or recorded."""
    from fastapi.testclient import TestClient
    from aqt.ai import summary
    from aqt.api.main import app, db
    from aqt.models import Fill, LlmCall, JobRun
    from aqt.sim import daily, jobs, ledger
    from aqt.sim.settings import resolve
    m = market
    monkeypatch.setattr(summary.get_settings(), "anthropic_api_key", None)
    start = m.dates[70]
    with session_scope(engine) as s:
        aid = ledger.open_account(s, "SYNTHETIC e2e", D(3_000_000), resolve("BALANCED", position_size_pct="0.30"),
                                  datetime.combine(start, time(9), tzinfo=TPE))
        daily.set_plan(s, aid, daily.AccountPlan("MECHANISM_TEST", "score_rank_v1", {"top_n": 3}))
        for d in m.dates[70:73]:
            scan_run.scan(s, d)
            if not any((j.params or {}).get("date") == str(d) for j in s.scalars(
                    select(JobRun).where(JobRun.job_name == "daily_update", JobRun.status == "SUCCESS"))):
                s.add(JobRun(job_name="daily_update", status="SUCCESS", params={"date": str(d)},
                             started_at=datetime.now(TPE), finished_at=datetime.now(TPE)))
    out = []
    for d in m.dates[70:73]:
        rr = jobs.run_pending(engine, d)
        out += [r for r in rr if r["account_id"] == aid]
    assert [r["date"] for r in out] == [str(d) for d in m.dates[70:73]] and out[0]["orders"] > 0
    with session_scope(engine) as s:
        assert s.scalars(select(Fill).where(Fill.account_id == aid)).all()           # orders filled at an open
        runs = s.scalars(select(JobRun).where(JobRun.job_name == "sim_daily")).all()
        mine = [j for j in runs if (j.params or {}).get("account_id") == str(aid)]
        assert len(mine) == 3 and all(j.status == "SUCCESS" for j in mine)
        assert all((j.result or {}).get("summary", {}).get("source") == "FALLBACK" for j in mine)
        assert s.scalar(select(LlmCall).where(LlmCall.purpose == summary.PURPOSE)) is None

    def _db():
        with session_scope(engine) as s:
            yield s
    app.dependency_overrides[db] = _db
    try:
        c = TestClient(app)
        sm = c.get(f"/api/sim/accounts/{aid}/summaries").json()
        assert len(sm["data"]) == 3 and all(x["source"] == "FALLBACK" for x in sm["data"])
        assert "not advice" in sm["note"]
        assert c.get("/api/scan/latest?limit=3").json()["scan_date"] == str(m.dates[72])
        assert c.get(f"/api/sim/accounts/{aid}/decisions").json()["data"]
    finally:
        app.dependency_overrides.clear()
