"""Runtime proof for the review package. Prints what each entry really does. SYNTHETIC test database only. Not committed."""
import pytest

from tests.test_observed_pit import *  # noqa: F401,F403
from tests.test_observed_pit import _Hostile, _probe, _REC


def _show(entry, table, fn):
    try:
        fn()
        print(f"RESULT | {entry} | {table} | ALLOWED", flush=True)
    except observed.DatasetNotAllowed as e:
        print(f"RESULT | {entry} | {table} | REFUSED | {e}", flush=True)


@pytest.mark.parametrize("table", TABLES)
def test_demo(engine, market, monkeypatch, tmp_path, table):
    cfg = BacktestConfig(start=market.dates[0], end=market.dates[3])
    d = market.dates[3]
    with session_scope(engine) as s:
        _show("backtest: run_backtest", table, lambda: run_backtest(s, _Hostile(table), cfg))
        _show("dataview: stored_dataset", table, lambda: DataView(s, d).stored_dataset(table))
        with monkeypatch.context() as m:
            m.setattr(DataView, "_pit_factors", lambda self, *a: _probe(s, table))
            _show("dataview: history", table, lambda: DataView(s, d).history([1], 5))
        for entry, args in (("out_of_sample", ()), ("walk_forward", (1, 1))):
            with monkeypatch.context() as m:
                m.setattr(evaluation, "trading_days", lambda *a, **k: _probe(s, table))
                _show(f"evaluation: {entry}", table, lambda: getattr(evaluation, entry)(s, "cash_baseline", [{}], cfg, *args))
        with monkeypatch.context() as m:
            m.setattr(universe, "blocked_securities", lambda *a, **k: _probe(s, table))
            _show("selection: build_universe", table, lambda: universe.build_universe(s, d))
        _show("unmarked code, no capability", table, lambda: _probe(s, table))
        with capability("INGEST"), research_guard():
            _show("research with INGEST capability held", table, lambda: _probe(s, table))
        code = s.query(Security.code).filter(Security.market == "TWSE").first()[0]
        for v in _REC.values():
            v.code = code
        calls = {"institutional_trades": lambda: repo.upsert_institutional(s, [_REC["i"]], "TWSE", "t", None),
                 "margin_trades": lambda: repo.upsert_margin(s, [_REC["m"]], "TWSE", "t", None),
                 "valuations": lambda: repo.upsert_valuations(s, [_REC["v"]], "TWSE", "t", None)}
        _show("repository: direct upsert, no capability", table, calls[table])
    if table == "institutional_trades":
        with session_scope(engine) as s:
            _show("quality: check_institutional direct", table, lambda: quality.check_institutional(s, d))
        _show("integrity: run_integrity_check direct", "first restricted table hit", lambda: run_integrity_check(engine, market.dates[0], d, str(tmp_path), sha_sample=1))
        c = TestClient(app)
        r = c.get(f"/api/stocks/{code}/institutional")
        print(f"RESULT | API GET institutional default | {table} | HTTP {r.status_code} | {r.json().get('detail')}", flush=True)
        r = c.get(f"/api/stocks/{code}/institutional?purpose=research")
        print(f"RESULT | API GET institutional purpose=research | {table} | HTTP {r.status_code} | {r.json().get('detail')}", flush=True)
        r = c.get(f"/api/stocks/{code}/institutional?purpose=display")
        print(f"RESULT | API GET institutional purpose=display | {table} | HTTP {r.status_code} | labelled: {'pit_warning' in r.json()}", flush=True)
        r = c.get("/api/data/coverage")
        print(f"RESULT | API GET coverage | {table} | HTTP {r.status_code} | fields {sorted(r.json()['institutional_trades'])}", flush=True)
    res = None
    with session_scope(engine) as s:
        res = run_backtest(s, MaTrendMomentum(), cfg)
    print(f"RESULT | pure technical backtest | no restricted table | ALLOWED | equity points {len(res.equity_curve)}", flush=True)
