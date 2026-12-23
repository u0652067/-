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
