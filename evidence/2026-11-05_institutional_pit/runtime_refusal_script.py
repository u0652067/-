"""Runtime proof for the review package. Prints what each entry really does. SYNTHETIC test database only. Not committed."""
import pytest

from tests.test_observed_pit import *  # noqa: F401,F403
from tests.test_observed_pit import _FORMS, _Hostile, _MODELS, _REC, _RAW, _probe


def _show(entry, table, fn):
    try:
        out = fn()
        print(f"RESULT | {entry} | {table} | ALLOWED | {type(out).__name__}", flush=True)
    except observed.DatasetNotAllowed as e:
        print(f"RESULT | {entry} | {table} | REFUSED | {e}", flush=True)
    except TypeError as e:
        print(f"RESULT | {entry} | {table} | TYPEERROR | {e}", flush=True)


@pytest.mark.parametrize("table", TABLES)
def test_demo(engine, market, monkeypatch, tmp_path, table):
    cfg = BacktestConfig(start=market.dates[0], end=market.dates[3])
    d = market.dates[3]
    model = _MODELS[table]
    with session_scope(engine) as s:
        _show("backtest: run_backtest", table, lambda: run_backtest(s, _Hostile(table), cfg))
        _show("dataview: stored_dataset", table, lambda: DataView(s, d).stored_dataset(table))
        for entry, args in (("out_of_sample", ()), ("walk_forward", (1, 1))):
            with monkeypatch.context() as m:
                m.setattr(evaluation, "trading_days", lambda *a, **k: _probe(s, table))
                _show(f"evaluation: {entry}", table, lambda: getattr(evaluation, entry)(s, "cash_baseline", [{}], cfg, *args))
        with monkeypatch.context() as m:
            m.setattr(universe, "blocked_securities", lambda *a, **k: _probe(s, table))
            _show("selection: build_universe", table, lambda: universe.build_universe(s, d))
        _show("unmarked code, ORM read, no capability", table, lambda: _probe(s, table))
        with capability("INGEST"), research_guard():
            _show("research with INGEST capability held", table, lambda: _probe(s, table))
        for form in ("orm_aliased", "subquery", "cte", "join", "upper_case_name", "schema_qualified", "delete"):
            with research_guard():
                _show(f"research, written as {form}", table, lambda: s.execute(_FORMS[form](model, table)))
        with research_guard():
            _show("research, raw text()", table, lambda: s.execute(text(f"select * from {table}")))
            _show("research, raw text() with odd spacing and case", table, lambda: s.execute(text(f"SELECT   *\n\tFROM   {table.upper()}")))
            _show("research, exec_driver_sql", table, lambda: s.connection().exec_driver_sql(f"select * from {table}"))
            _show("research, unrelated raw select 1", table, lambda: s.execute(text("select 1")))
        _show("outside research, raw text(), no capability (residual gap)", table, lambda: s.execute(text(f"select count(*) from {table}")))
        code = s.query(Security.code).filter(Security.market == "TWSE").first()[0]
        for v in _REC.values():
            v.code = code
        calls = {"institutional_trades": lambda: repo.upsert_institutional(s, [_REC["i"]], "TWSE", "t", None),
                 "margin_trades": lambda: repo.upsert_margin(s, [_REC["m"]], "TWSE", "t", None),
                 "valuations": lambda: repo.upsert_valuations(s, [_REC["v"]], "TWSE", "t", None)}
        _show("repository: direct upsert, no capability", table, calls[table])
    if table == "institutional_trades":
        with session_scope(engine) as s:
            _show("audit service quality.check_institutional (outside research)", table, lambda: quality.check_institutional(s, d))
            with research_guard():
                _show("audit service quality.check_institutional (inside research)", table, lambda: quality.check_institutional(s, d))
        _show("audit service run_integrity_check (outside research)", table, lambda: run_integrity_check(engine, market.dates[0], d, str(tmp_path), sha_sample=1))
        with research_guard():
            _show("audit service run_integrity_check (inside research)", table, lambda: run_integrity_check(engine, market.dates[0], d, str(tmp_path), sha_sample=1))
        rec = run_integrity_check(engine, market.dates[0], d, str(tmp_path), sha_sample=1)
        _show("research entry handed an AuditRecord", table, lambda: guarded(lambda x: x)({"hint": rec}))
        import pandas as pd

        @audit_only
        def leak():
            return pd.DataFrame({"a": [1]})
        _show("audit service returning a DataFrame", table, leak)
        c = TestClient(app)
        for q in ("", "?purpose=research", "?purpose=display"):
            r = c.get(f"/api/stocks/{code}/institutional{q}")
            print(f"RESULT | API GET institutional{q} | {table} | HTTP {r.status_code} | header X-PIT-Not-For-Research={r.headers.get('x-pit-not-for-research')}", flush=True)
        r = c.get("/api/data/coverage")
        print(f"RESULT | API GET coverage | {table} | HTTP {r.status_code} | fields {sorted(r.json()['institutional_trades'])}", flush=True)
    from aqt.jobs.runtime import set_state  # the integrity check above rewrote the readiness record for its short window
    set_state(engine, "data_readiness", {"technical_backtest_ready": True, "fundamental_backtest_ready": False, "coverage_complete": True, "quality_status": "REVIEWED_WITH_EXCLUSIONS", "window": "2019-01-01..2099-12-31"})
    with session_scope(engine) as s:
        res = run_backtest(s, MaTrendMomentum(), cfg)
    print(f"RESULT | pure technical backtest | no restricted table | ALLOWED | equity points {len(res.equity_curve)}", flush=True)
