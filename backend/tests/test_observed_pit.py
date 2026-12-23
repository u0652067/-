"""Institutional data revised after its rule time must never reach a decision before it was observed."""
import gzip
import hashlib
import importlib.util
import json
import logging
import os
import re
import subprocess
import sys
from datetime import date, datetime, time

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import func, select, text

from fastapi.testclient import TestClient

from aqt import capability as capability_module
from aqt.api.main import app
from aqt.capability import AuditList, AuditOnly, AuditRecord, audit_only, capability, guarded, research_guard
from aqt.data import fundamentals, observed, pipeline, quality, universe
from aqt.data import repository as repo
from aqt.data.integrity import run_integrity_check
from aqt.data.records import InstitutionalRecord, MarginRecord, ValuationRecord
from aqt.data.pit import at_tpe
from aqt.data.sources import twse
from aqt.db import session_scope
from aqt.models import InstitutionalTrade, MarginTrade, Security, Valuation
from aqt.research import dry_run, evaluation
from aqt.research.dataview import DataView
from aqt.research.engine import Backtester, BacktestConfig, run_backtest
from aqt.research.strategies import MaTrendMomentum, Strategy

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _insert(engine, payload, d, fetched_at):
    body = json.dumps(payload, ensure_ascii=False).encode()
    with engine.begin() as c:
        c.execute(text(
            "INSERT INTO raw_payloads (source, dataset, url, params, data_date, fetched_at, http_status, sha256, "
            "content_gz, parse_status) VALUES ('twse','twse_institutional','test','{}',:d,:f,200,:s,:g,'OK')"),
            {"d": d, "f": fetched_at, "s": hashlib.sha256(body).hexdigest(), "g": gzip.compress(body)})


@pytest.fixture()
def revised(engine, fetcher, synthetic_market):
    """SYNTHETIC. Day d: first version seen 17:45, revised version seen 22:15, stored row holds the revision."""
    m = synthetic_market
    d, next_day = m.dates[0], m.dates[1]
    pipeline.run_daily_update(engine, d, fetcher)
    pipeline.run_daily_update(engine, next_day, fetcher)
    with engine.begin() as c:
        gz = c.execute(text("SELECT content_gz FROM raw_payloads WHERE dataset='twse_institutional' AND data_date=:d"),
                       {"d": d}).scalar()
    first = json.loads(gzip.decompress(gz))
    second = json.loads(json.dumps(first))
    i = [n for n, f in enumerate(second["fields"]) if "三大法人買賣超" in f][0]
    code = second["data"][0][0]
    second["data"][0][i] = "999,999"
    _insert(engine, first, d, at_tpe(d, time(17, 45)))
    _insert(engine, second, d, at_tpe(d, time(22, 15)))
    with capability("TEST_HARNESS"), session_scope(engine) as s:
        sid = s.query(Security.id).filter(Security.code == code, Security.market == "TWSE").scalar()
        before = int(twse.parse_institutional(first, d).records[0].total_net)
        s.query(InstitutionalTrade).filter_by(security_id=sid, trade_date=d).update({"total_net": 999999})
        assert s.query(InstitutionalTrade.available_at).filter_by(security_id=sid, trade_date=d).scalar() \
            == at_tpe(d, time(16, 30))
    return sid, d, next_day, before


def _value(s, sid, d, as_of, at):
    df = observed.institutional_as_observed(s, [sid], as_of, at)
    return df[df.d == d].total_net.tolist()


@pytest.mark.parametrize("t,expected", [(time(16, 30), []), (time(17, 44), []), (time(17, 45), "first"),
                                        (time(18, 0), "first"), (time(22, 14), "first"), (time(22, 15), "second")])
def test_same_day_decision_sees_only_what_was_observed(engine, revised, t, expected):
    sid, d, _, before = revised
    want = {"first": [before], "second": [999999]}.get(expected, []) if expected else []
    with session_scope(engine) as s:
        assert _value(s, sid, d, d, at_tpe(d, t)) == want


def test_next_day_sees_the_revision_only_after_it_was_observed(engine, revised):
    sid, d, next_day, _ = revised
    with session_scope(engine) as s:
        assert _value(s, sid, d, next_day, at_tpe(next_day, time(9, 0))) == [999999]
        assert DataView(s, next_day).institutional_observed([sid]).query("d == @d").total_net.tolist() == [999999]


def test_stored_table_would_have_leaked_the_revision(engine, revised):
    """The stored row claims 16:30 and already holds the 22:15 value: this is why it cannot be read."""
    sid, d, _, before = revised
    with session_scope(engine) as s:
        with capability("TEST_HARNESS"):
            row = s.query(InstitutionalTrade).filter_by(security_id=sid, trade_date=d).one()
            assert row.available_at <= at_tpe(d, time(18, 0)) and row.total_net == 999999 != before
        assert _value(s, sid, d, d, at_tpe(d, time(18, 0))) == [before]


def test_history_fetched_later_is_empty_for_past_decisions(engine, fetcher, synthetic_market):
    m = synthetic_market
    d = m.dates[0]
    pipeline.run_daily_update(engine, d, fetcher)  # fetched now, long after d
    with session_scope(engine) as s:
        sids = [x for (x,) in s.query(Security.id).all()]
        assert observed.institutional_as_observed(s, sids, d, at_tpe(d, time(18, 0))).empty
        assert DataView(s, d).institutional_observed(sids).empty


def test_naive_decision_time_is_refused(engine):
    with session_scope(engine) as s, pytest.raises(ValueError):
        observed.institutional_as_observed(s, [1], date(2026, 1, 1), datetime(2026, 1, 1, 18))


def test_restricted_tables_are_not_read_by_any_research_or_selection_code():
    names = re.compile(r"\b(InstitutionalTrade|MarginTrade|Valuation|institutional_trades|margin_trades|valuations)\b")
    roots = [os.path.join(BACKEND, "aqt", "research"), os.path.join(BACKEND, "aqt", "indicators")]
    files = [os.path.join(r, f) for root in roots for r, _, fs in os.walk(root) for f in fs if f.endswith(".py")]
    files += [os.path.join(BACKEND, "aqt", "data", f) for f in ("universe.py", "tradability.py", "fundamentals.py")]
    assert len(files) > 8
    hits = [p for p in files if names.search(open(p, encoding="utf-8").read())]
    assert hits == []
    assert set(observed.RESTRICTED_TABLES) == {"institutional_trades", "margin_trades", "valuations"}


def test_technical_views_are_unchanged(engine, revised):
    sid, d, next_day, _ = revised
    with session_scope(engine) as s:
        v = DataView(s, next_day)
        assert not v.history([sid], 5).empty and v.universe() is not None


def test_proposed_migration_applies_and_reverts_without_touching_the_chain(engine):
    p = os.path.join(BACKEND, "alembic", "proposed", "0005b_institutional_observations.py")
    assert not os.path.exists(os.path.join(BACKEND, "alembic", "versions", os.path.basename(p)))
    spec = importlib.util.spec_from_file_location("proposed_0005b", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    with engine.begin() as c:
        with Operations.context(MigrationContext.configure(c)):
            mod.upgrade()
        assert c.execute(text("SELECT to_regclass('institutional_observations')")).scalar()
    with pytest.raises(Exception), engine.begin() as c:
        c.execute(text("TRUNCATE institutional_observations"))
    with engine.begin() as c:
        with Operations.context(MigrationContext.configure(c)):
            mod.downgrade()
        assert c.execute(text("SELECT to_regclass('institutional_observations')")).scalar() is None


TABLES = ("institutional_trades", "margin_trades", "valuations")
_REC = {"i": InstitutionalRecord("x", "x", date(2024, 1, 2)), "m": MarginRecord("x", "x", date(2024, 1, 2)),
        "v": ValuationRecord("x", "x", date(2024, 1, 2), None, None, None)}


_MODELS = {"institutional_trades": InstitutionalTrade, "margin_trades": MarginTrade, "valuations": Valuation}


def _probe(session, table):
    """A read written with SQLAlchemy constructs, as research code has to write it."""
    return session.execute(select(func.count()).select_from(_MODELS[table])).scalar()


def _refused(fn, table):
    with pytest.raises(observed.DatasetNotAllowed) as e:
        fn()
    assert "PIT revision-time risk" in str(e.value) and table in str(e.value)


class _Hostile(Strategy):
    """A strategy that reaches around the DataView and goes straight to the session."""
    code = "hostile"

    def __init__(self, table):
        super().__init__()
        self.table = table

    def is_decision_day(self, d, prev):
        return True

    def target_weights(self, view, holdings):
        _probe(view._s, self.table)
        return {}


@pytest.fixture()
def market(engine, fetcher, synthetic_market):
    from aqt.jobs.runtime import set_state
    m = synthetic_market
    for d in m.dates[:4]:
        pipeline.run_daily_update(engine, d, fetcher)
    set_state(engine, "data_readiness", {"technical_backtest_ready": True, "fundamental_backtest_ready": False,
                                         "coverage_complete": True, "quality_status": "REVIEWED_WITH_EXCLUSIONS",
                                         "window": "2019-01-01..2099-12-31"})
    return m


@pytest.mark.parametrize("table", TABLES)
def test_backtest_entry_refuses(engine, market, table):
    cfg = BacktestConfig(start=market.dates[0], end=market.dates[3])
    with session_scope(engine) as s:
        _refused(lambda: run_backtest(s, _Hostile(table), cfg), table)


@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize("entry", ["out_of_sample", "walk_forward"])
def test_evaluation_entries_refuse(engine, market, monkeypatch, table, entry):
    cfg = BacktestConfig(start=market.dates[0], end=market.dates[3])
    with session_scope(engine) as s:
        monkeypatch.setattr(evaluation, "trading_days", lambda *a, **k: _probe(s, table))
        args = (1, 1) if entry == "walk_forward" else ()
        _refused(lambda: getattr(evaluation, entry)(s, "cash_baseline", [{}], cfg, *args), table)


@pytest.mark.parametrize("table", TABLES)
def test_selection_entry_refuses(engine, market, monkeypatch, table):
    with session_scope(engine) as s:
        monkeypatch.setattr(universe, "blocked_securities", lambda *a, **k: _probe(s, table))
        _refused(lambda: universe.build_universe(s, market.dates[3]), table)


@pytest.mark.parametrize("table", TABLES)
def test_dataview_refuses_direct_and_indirect_reads(engine, market, monkeypatch, table):
    with session_scope(engine) as s:
        view = DataView(s, market.dates[3])
        _refused(lambda: view.stored_dataset(table), table)
        priced = s.execute(text("SELECT min(security_id) FROM daily_prices WHERE close IS NOT NULL")).scalar()
        monkeypatch.setattr(DataView, "_pit_factors", lambda self, *a: _probe(s, table))
        _refused(lambda: view.history([priced], 5), table)


@pytest.mark.parametrize("entry", [
    Backtester.run, evaluation.run_and_save, evaluation.out_of_sample, evaluation.walk_forward, universe.build_universe,
    fundamentals.latest_statements_as_of, dry_run.main, DataView.universe, DataView.history, DataView.indicators,
    DataView.institutional_observed, DataView.index_close, DataView.security_types, DataView.fundamentals],
    ids=lambda f: f.__qualname__)
def test_every_entry_point_is_guarded(entry):
    assert entry.research_guarded is True


def test_every_public_dataview_read_is_guarded():
    public = [n for n, f in vars(DataView).items() if callable(f) and not n.startswith("_") and n != "stored_dataset"]
    assert len(public) >= 7 and all(getattr(getattr(DataView, n), "research_guarded", False) for n in public)


# PHASE 4: the daily scan (writes ScanRun / StockScore) and the read-only API that shows it. Reviewed here: the scan reads
# market data only through DataView (research session, guarded) and never names a restricted table.
SCAN_USERS = {os.path.join("aqt", "scan", "run.py"), os.path.join("aqt", "api", "main.py")}


def test_scan_code_never_names_a_restricted_table():
    for rel in ("aqt/scan/run.py", "aqt/scan/score.py"):  # the API's own table reads are covered by its guard tests
        src = open(os.path.join(BACKEND, rel), encoding="utf-8").read()
        assert not re.search(r"\b(InstitutionalTrade|MarginTrade|Valuation|institutional_trades|margin_trades|valuations)\b",
                             src), rel
    assert "DataView(" in open(os.path.join(BACKEND, "aqt", "scan", "run.py"), encoding="utf-8").read()


def test_no_scanner_exists_yet_outside_the_guard():
    """ScanRun / StockScore: only the reviewed PHASE 4 users above. Any new user has to come through this test."""
    hits = []
    for r, _, fs in os.walk(os.path.join(BACKEND, "aqt")):
        for f in fs:
            p = os.path.join(r, f)
            if f.endswith(".py") and "models" not in p and re.search(r"\b(ScanRun|StockScore|scan_runs|stock_scores)\b", open(p, encoding="utf-8").read()):
                hits.append(os.path.relpath(p, BACKEND))
    assert set(hits) <= SCAN_USERS, hits


@pytest.mark.parametrize("table", TABLES)
def test_any_query_without_a_capability_refuses(engine, market, table):
    """Default deny: this code path was never marked by anything."""
    with session_scope(engine) as s:
        _refused(lambda: _probe(s, table), table)
    with engine.connect() as c:
        _refused(lambda: c.execute(select(_MODELS[table].__table__).limit(1)), table)


@pytest.mark.parametrize("table", TABLES)
def test_research_refuses_even_with_a_capability(engine, market, table):
    with session_scope(engine) as s, capability("INGEST"), research_guard():
        _refused(lambda: _probe(s, table), table)


@pytest.mark.parametrize("name,table", [("DISPLAY", "margin_trades"), ("DISPLAY", "valuations"),
                                        ("OPERATIONS_METADATA", "margin_trades"), ("OPERATIONS_METADATA", "valuations")])
def test_a_capability_opens_only_its_own_tables(engine, market, name, table):
    with session_scope(engine) as s, capability(name):
        _refused(lambda: _probe(s, table), table)


def test_unknown_capability_grants_nothing():
    with pytest.raises(KeyError), capability("RESEARCH"):
        pass
    assert "TEST_HARNESS" not in open(capability_module.__file__, encoding="utf-8").read()


@pytest.mark.parametrize("table,call", [
    ("institutional_trades", lambda s: repo.upsert_institutional(s, [_REC["i"]], "TWSE", "t", None)),
    ("margin_trades", lambda s: repo.upsert_margin(s, [_REC["m"]], "TWSE", "t", None)),
    ("valuations", lambda s: repo.upsert_valuations(s, [_REC["v"]], "TWSE", "t", None))],
    ids=["institutional", "margin", "valuation"])
def test_repository_direct_write_refuses(engine, market, table, call):
    with session_scope(engine) as s:
        code = s.query(Security.code).filter(Security.market == "TWSE").first()[0]
        for k, v in _REC.items():
            v.code = code
        _refused(lambda: call(s), table)


def test_quality_check_is_an_audit_service(engine, market):
    """Allowed as a service, returns a marked list, and is refused inside research."""
    with session_scope(engine) as s:
        out = quality.check_institutional(s, market.dates[0])
        assert isinstance(out, AuditList)
        with research_guard(), pytest.raises(observed.DatasetNotAllowed, match="PIT revision-time risk"):
            quality.check_institutional(s, market.dates[0])


def test_integrity_check_is_an_audit_service(engine, market, tmp_path):
    out = run_integrity_check(engine, market.dates[0], market.dates[3], str(tmp_path), sha_sample=1)
    assert isinstance(out, AuditRecord) and out["window"]
    with research_guard(), pytest.raises(observed.DatasetNotAllowed, match="PIT revision-time risk"):
        run_integrity_check(engine, market.dates[0], market.dates[3], str(tmp_path), sha_sample=1)


def test_api_institutional_refuses_by_default_and_labels_display(engine, market):
    c = TestClient(app)
    with session_scope(engine) as s:
        code = s.query(Security.code).filter(Security.market == "TWSE").first()[0]
    for bad in (f"/api/stocks/{code}/institutional", f"/api/stocks/{code}/institutional?purpose=research"):
        r = c.get(bad)
        assert r.status_code == 403 and "PIT revision-time risk" in r.json()["detail"]
    r = c.get(f"/api/stocks/{code}/institutional?purpose=display")
    assert r.status_code == 200 and "not for research" in r.json()["pit_warning"]


def test_api_coverage_exposes_only_range_and_count(engine, market):
    body = TestClient(app).get("/api/data/coverage").json()["institutional_trades"]
    assert set(body) == {"from", "to", "rows"} and body["rows"] > 0


def test_operations_keep_working_through_their_capability(engine, market, monkeypatch, tmp_path):
    monkeypatch.setattr("aqt.db.get_engine", lambda *a, **k: engine)
    from aqt import cli
    cli.main(["integrity-check", "--start", str(market.dates[0]), "--end", str(market.dates[3]), "--out", str(tmp_path)])
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM data_quality_issues")).scalar() >= 0


def test_pure_technical_backtest_still_runs(engine, market):
    cfg = BacktestConfig(start=market.dates[0], end=market.dates[3])
    with session_scope(engine) as s:
        res = run_backtest(s, MaTrendMomentum(), cfg)
        assert res.equity_curve and not DataView(s, market.dates[3]).history(
            [x for (x,) in s.query(Security.id).limit(3)], 3).empty


def test_only_the_named_operational_modules_mention_the_tables():
    """Anything new that touches these tables has to be added here on purpose, with a capability."""
    allowed = {"api/main.py", "data/pipeline.py", "data/repository.py", "data/quality.py", "data/integrity.py",
               "data/pit.py", "capability.py", "data/reconcile.py", "table_audit.py"}  # last two arrive with PR #7, #9
    names = re.compile(r"\b(InstitutionalTrade|MarginTrade|Valuation|institutional_trades|margin_trades|valuations)\b")
    hits = set()
    for r, _, fs in os.walk(os.path.join(BACKEND, "aqt")):
        for f in fs:
            p = os.path.join(r, f)
            rel = os.path.relpath(p, os.path.join(BACKEND, "aqt")).replace(os.sep, "/")
            if f.endswith(".py") and not rel.startswith("models/") and names.search(open(p, encoding="utf-8").read()):
                hits.add(rel)
    assert hits - allowed == set()


def test_missing_version_never_falls_back_to_current_value_or_rule_time(engine, fetcher, synthetic_market):
    """Stored row exists with available_at 16:30 and no response was received in time: no data, at any hour."""
    m = synthetic_market
    d = m.dates[0]
    pipeline.run_daily_update(engine, d, fetcher)
    with session_scope(engine) as s:
        with capability("TEST_HARNESS"):
            row = s.query(InstitutionalTrade).first()
        assert row.available_at == at_tpe(d, time(16, 30))
        for t in (time(16, 30), time(18, 0), time(23, 59)):
            assert observed.institutional_as_observed(s, [row.security_id], d, at_tpe(d, t)).empty
        for day in (m.dates[1], m.dates[2]):
            assert observed.institutional_as_observed(s, [row.security_id], day, at_tpe(day, time(18, 0))).empty


def test_gap_day_is_not_filled_from_a_neighbouring_version(engine, revised):
    """Only the days with a version come back: nothing is carried forward onto a day without one."""
    sid, d, next_day, _ = revised
    with session_scope(engine) as s:
        df = observed.institutional_as_observed(s, [sid], next_day, at_tpe(next_day, time(18, 0)))
    assert set(df.d) == {d}


def test_unusable_response_is_not_a_version(engine, revised):
    sid, d, _, before = revised
    with engine.begin() as c:
        c.execute(text("INSERT INTO raw_payloads (source, dataset, url, params, data_date, fetched_at, http_status, "
                       "sha256, content_gz, parse_status) SELECT source, dataset, url, params, data_date, :f, 200, "
                       "repeat('0', 64), content_gz, 'ERROR' FROM raw_payloads WHERE dataset='twse_institutional' "
                       "AND data_date=:d ORDER BY fetched_at LIMIT 1"), {"f": at_tpe(d, time(20, 0)), "d": d})
    with session_scope(engine) as s:
        assert _value(s, sid, d, d, at_tpe(d, time(21, 0))) == [before]


@pytest.mark.parametrize("table", TABLES)
def test_audit_only_may_read_for_verification(engine, market, table):
    with session_scope(engine) as s:
        _refused(lambda: _probe(s, table), table)
        with capability("AUDIT_ONLY"):
            assert _probe(s, table) > 0


def test_audit_only_entries_work_through_the_context(engine, market, tmp_path):
    with session_scope(engine) as s:
        assert quality.check_institutional(s, market.dates[0]) is not None
    assert run_integrity_check(engine, market.dates[0], market.dates[3], str(tmp_path), sha_sample=1)["window"]


def test_audit_only_cannot_be_used_inside_research(engine, market):
    with session_scope(engine) as s, capability("AUDIT_ONLY"), research_guard():
        _refused(lambda: _probe(s, "margin_trades"), "margin_trades")


def test_audit_result_cannot_be_opened_in_research():
    carried = AuditOnly({"total_net": 1})
    assert carried.for_audit() == {"total_net": 1}
    with research_guard(), pytest.raises(observed.DatasetNotAllowed, match="PIT revision-time risk"):
        carried.for_audit()


def test_audit_result_cannot_be_passed_to_a_research_entry():
    carried = AuditOnly([1])
    for call in (lambda: guarded(lambda x: x)(carried), lambda: guarded(lambda x: x)(x=carried)):
        with pytest.raises(observed.DatasetNotAllowed, match="PIT revision-time risk"):
            call()


def test_audit_result_cannot_be_read_around_the_wrapper():
    import pickle
    carried = AuditOnly([1, 2])
    assert "hidden" in repr(carried)
    with pytest.raises(TypeError):
        list(carried)
    with pytest.raises(TypeError):
        carried[0]
    with pytest.raises(observed.DatasetNotAllowed):
        pickle.dumps(carried)


def test_research_entry_given_an_audit_result_is_refused(engine, market):
    with session_scope(engine) as s:
        with pytest.raises(observed.DatasetNotAllowed, match="PIT revision-time risk"):
            universe.build_universe(AuditOnly(s), market.dates[3])


def test_audit_read_is_logged_with_the_risk(caplog):
    logger = logging.getLogger("aqt.capability")
    logger.addHandler(caplog.handler)
    try:
        with capability("AUDIT_ONLY"):
            pass
    finally:
        logger.removeHandler(caplog.handler)
    assert "PIT revision-time risk" in caplog.text and "not a research input" in caplog.text


def test_research_code_does_not_import_audit_modules():
    audit = re.compile(r"(from|import)\s+[\w.]*\b(integrity|quality|quality_review|reconcile|table_audit)\b")
    roots = [os.path.join(BACKEND, "aqt", "research"), os.path.join(BACKEND, "aqt", "indicators")]
    files = [os.path.join(r, f) for root in roots for r, _, fs in os.walk(root) for f in fs if f.endswith(".py")]
    files += [os.path.join(BACKEND, "aqt", "data", f) for f in ("universe.py", "fundamentals.py", "tradability.py")]
    assert [p for p in files if audit.search(open(p, encoding="utf-8").read())] == []


def test_audit_function_is_refused_inside_research_even_without_sql():
    @audit_only
    def read_ledger():
        return {"ok": True}
    assert read_ledger() == {"ok": True} and isinstance(read_ledger(), AuditRecord)
    with research_guard(), pytest.raises(observed.DatasetNotAllowed, match="PIT revision-time risk"):
        read_ledger()


@pytest.mark.parametrize("wrap", [lambda r: r, lambda r: {"a": r}, lambda r: [r], lambda r: (1, {"x": [r]})],
                         ids=["plain", "in_dict", "in_list", "nested"])
def test_audit_record_cannot_be_handed_to_a_research_entry(wrap):
    rec = AuditRecord(total_net=1)
    with pytest.raises(observed.DatasetNotAllowed, match="PIT revision-time risk"):
        guarded(lambda x: x)(wrap(rec))


def test_audit_record_inside_strategy_params_is_refused(engine, market):
    cfg = BacktestConfig(start=market.dates[0], end=market.dates[3])
    strategy = MaTrendMomentum(params={"hint": AuditRecord(total_net=1)})
    with session_scope(engine) as s, pytest.raises(observed.DatasetNotAllowed, match="PIT revision-time risk"):
        Backtester(s, strategy, cfg).run()


def test_new_security_ids_follow_code_order_whatever_the_input_order(engine, market):
    """Regression: a set made ids depend on PYTHONHASHSEED, so fresh databases numbered stocks differently."""
    items = [("7777", "b", "TWSE"), ("7775", "a", "TWSE"), ("7776", "c", "TPEX")]
    with session_scope(engine) as s:
        ids = repo.ensure_securities(s, items)
        assert ids[("7775", "TWSE")] < ids[("7776", "TPEX")] < ids[("7777", "TWSE")]


_ID_PROBE = """
import json, sys
from aqt.data import repository as repo
from aqt.db import get_engine, session_scope
items = [("2330", "a", "TWSE"), ("2317", "b", "TWSE"), ("1234", "c", "TWSE"), ("6488", "d", "TPEX"),
         ("0050", "e", "TWSE"), ("9999", "f", "TWSE")]
with session_scope(get_engine()) as s:
    ids = repo.ensure_securities(s, items)
    print(json.dumps([c for (c, m), i in sorted(ids.items(), key=lambda kv: kv[1])]))  # codes in id order
    s.rollback()
"""


def test_security_ids_do_not_depend_on_the_hash_seed(engine):
    """Real ensure_securities in separate processes, one per seed, against the same empty database."""
    outs = {}
    for seed in ("0", "1", "15", "39"):
        r = subprocess.run([sys.executable, "-c", _ID_PROBE], env={**os.environ, "PYTHONHASHSEED": seed}, cwd=BACKEND,
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[-500:]
        outs[seed] = json.loads(r.stdout.strip().splitlines()[-1])
    assert all(v == outs["0"] for v in outs.values()), outs  # a sequence survives a rollback: compare the order only
    assert outs["0"] == sorted(outs["0"])  # ids follow code order


# ------------------------------------------------------------------ the guard identifies datasets by table objects
from sqlalchemy import Column, Integer, MetaData, Table, column, exists, literal_column, table as light_table, union_all  # noqa: E402
from sqlalchemy.orm import aliased  # noqa: E402
from sqlalchemy.schema import CreateTable  # noqa: E402

from aqt.capability import Dataset, assert_summary, classify  # noqa: E402
from aqt.models import DailyPrice  # noqa: E402

_FORMS = {
    "orm_select": lambda m, t: select(m),
    "orm_count": lambda m, t: select(func.count()).select_from(m),
    "orm_column_with_condition": lambda m, t: select(m.security_id).where(m.security_id > 0).limit(1),
    "orm_aliased": lambda m, t: select(aliased(m)),
    "core_table": lambda m, t: select(m.__table__),
    "core_alias": lambda m, t: select(m.__table__.alias("renamed")),
    "subquery": lambda m, t: select(select(m.__table__).subquery()),
    "cte": lambda m, t: select(select(m.__table__).cte("c")),
    "join": lambda m, t: select(DailyPrice.security_id).join(m.__table__, m.__table__.c.security_id == DailyPrice.security_id),
    "scalar_subquery": lambda m, t: select(DailyPrice.security_id, select(func.count()).select_from(m).scalar_subquery()),
    "exists": lambda m, t: select(Security.id).where(exists().where(m.__table__.c.security_id == Security.id)),
    "union": lambda m, t: union_all(select(m.security_id), select(DailyPrice.security_id)),
    "lightweight_table": lambda m, t: select(column("security_id")).select_from(light_table(t)),
    "upper_case_name": lambda m, t: select(column("security_id")).select_from(light_table(t.upper())),
    "schema_qualified": lambda m, t: select(column("security_id")).select_from(light_table(t, schema="public")),
    "delete": lambda m, t: m.__table__.delete().where(m.security_id < 0),
    "update": lambda m, t: m.__table__.update().where(m.security_id < 0).values(security_id=m.security_id),
}


@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize("form", sorted(_FORMS))
def test_restricted_dataset_is_found_however_the_statement_is_written(engine, market, table, form):
    stmt = _FORMS[form](_MODELS[table], table)
    assert Dataset(table).value in classify(stmt)[0]
    with session_scope(engine) as s, research_guard():
        _refused(lambda: s.execute(stmt), table)
    with session_scope(engine) as s:  # outside research and without a capability
        _refused(lambda: s.execute(stmt), table)


@pytest.mark.parametrize("table", TABLES)
def test_reflected_table_is_found(engine, market, table):
    reflected = Table(table, MetaData(), autoload_with=engine)
    with session_scope(engine) as s, research_guard():
        _refused(lambda: s.execute(select(reflected)), table)


_RAW = [
    "SELECT * FROM margin_trades", "SELECT   *\n\tFROM\n   MARGIN_TRADES", "select * from public.margin_trades",
    "select * from \"margin_trades\" as m", "/* margin_trades */ select 1", "select * from (select * from valuations) x",
    "select * from margin_trades where 1=1 -- comment", "select 1", "select * from daily_prices",
    "select * from " + "margin" + "_" + "trades", "WITH c AS (SELECT * FROM institutional_trades) SELECT * FROM c",
]


@pytest.mark.parametrize("sql", _RAW)
def test_raw_sql_inside_research_fails_closed_whatever_it_says(engine, market, sql):
    """Nothing is searched for in the text: any statement that is not a classifiable construct is refused."""
    with session_scope(engine) as s, research_guard():
        with pytest.raises(observed.DatasetNotAllowed, match="PIT revision-time risk"):
            s.execute(text(sql))
        with pytest.raises(observed.DatasetNotAllowed, match="PIT revision-time risk"):
            s.connection().exec_driver_sql(sql)


def test_other_raw_fragments_inside_research_fail_closed(engine, market):
    with session_scope(engine) as s, research_guard():
        for stmt in (select(Security.id).where(text("1=1")),
                     select(literal_column("(select count(*) from margin_trades)")),
                     select(Security.id).select_from(text("margin_trades")),
                     CreateTable(Table("zz_probe", MetaData(), Column("a", Integer)))):
            with pytest.raises(observed.DatasetNotAllowed, match="PIT revision-time risk"):
                s.execute(stmt)


def test_the_guard_does_not_read_sql_text_at_all(engine, market):
    """Names in values, labels and comments are not table objects: allowed. A table object is found with no name in sight."""
    with session_scope(engine) as s, research_guard():
        s.execute(select(Security.id.label("margin_trades")).where(Security.code == "valuations")).all()
        s.execute(select(DailyPrice.close).where(DailyPrice.security_id == 1).limit(1)).all()
        assert s.execute(select(func.count()).select_from(Security)).scalar() > 0
    renamed = MarginTrade.__table__.alias("totally_innocent_name")
    with session_scope(engine) as s, research_guard():
        _refused(lambda: s.execute(select(renamed)), "margin_trades")


def test_raw_sql_outside_research_is_not_classified__the_documented_residual_gap(engine, market):
    """Honest limit: outside a research entry, raw text() is not classified. Static tests limit which modules may name
    the tables, and research entries refuse raw SQL, but a person or module outside both is trusted."""
    with session_scope(engine) as s:
        assert s.execute(text("SELECT count(*) FROM margin_trades")).scalar() >= 0


def test_unknown_capability_name_still_grants_nothing():
    with pytest.raises(KeyError), capability("RESEARCH"):
        pass


# ------------------------------------------------------------------ audit boundary
def test_audit_service_returns_summaries_only():
    import pandas as pd

    @audit_only
    def ok():
        return {"rows": 3, "hash": "ab", "when": datetime(2026, 1, 1), "flags": [True, None], "nested": {"a": [1.5]}}
    assert isinstance(ok(), AuditRecord)
    for bad in (lambda: pd.DataFrame({"a": [1]}), lambda: [pd.Series([1])], lambda: {"q": (x for x in [1])},
                lambda: {"handle": print}, lambda: {"s": object()}):
        @audit_only
        def leak(bad=bad):
            return bad()
        with pytest.raises(TypeError, match="summaries only"):
            leak()


def test_audit_service_cannot_return_rows_sessions_or_query_handles(engine, market):
    with session_scope(engine) as s:
        @audit_only
        def rows():
            return list(s.execute(select(InstitutionalTrade).limit(2)).all())

        @audit_only
        def orm_objects():
            return s.scalars(select(InstitutionalTrade).limit(2)).all()

        @audit_only
        def result_handle():
            return s.execute(select(InstitutionalTrade))

        @audit_only
        def session_handle():
            return {"s": s}

        @audit_only
        def query_object():
            return {"q": select(InstitutionalTrade)}
        for fn in (rows, orm_objects, result_handle, session_handle, query_object):
            with pytest.raises(TypeError, match="summaries only"):
                fn()


def test_audit_list_cannot_be_handed_to_research():
    for wrap in (lambda r: r, lambda r: {"a": r}, lambda r: [r], lambda r: (1, {"x": [r]})):
        with pytest.raises(observed.DatasetNotAllowed, match="PIT revision-time risk"):
            guarded(lambda x: x)(wrap(AuditList([1])))


def test_only_the_controlled_services_open_restricted_datasets():
    """Who may hold which capability is fixed here; a new place has to be added on purpose and reviewed."""
    allowed = {"INGEST": {"data/pipeline.py"}, "DISPLAY": {"api/main.py"}, "OPERATIONS_METADATA": {"api/main.py"},
               "MIGRATION": set(), "AUDIT_ONLY": set()}
    audit_users = {"data/quality.py", "data/integrity.py", "data/reconcile.py", "table_audit.py"}  # last two: PR #9, #7
    found: dict[str, set] = {}
    users = set()
    for r, _, fs in os.walk(os.path.join(BACKEND, "aqt")):
        for f in fs:
            p = os.path.join(r, f)
            rel = os.path.relpath(p, os.path.join(BACKEND, "aqt")).replace(os.sep, "/")
            if not f.endswith(".py") or rel == "capability.py":
                continue
            src = open(p, encoding="utf-8").read()
            for name in re.findall(r'capability\("([A-Z_]+)"\)', src):
                found.setdefault(name, set()).add(rel)
            if re.search(r"^@audit_only", src, re.M):
                users.add(rel)
    assert {k: v for k, v in found.items()} == {k: v for k, v in allowed.items() if v}
    assert users <= audit_users and "data/quality.py" in users and "data/integrity.py" in users
    env = open(os.path.join(BACKEND, "alembic", "env.py"), encoding="utf-8").read()
    assert 'capability("MIGRATION")' in env


def test_assert_summary_accepts_what_the_services_really_return(engine, market, tmp_path):
    out = run_integrity_check(engine, market.dates[0], market.dates[3], str(tmp_path), sha_sample=1)
    assert_summary(out)


# ------------------------------------------------------------------ the fingerprint did not change with the rewrite
_LEGACY = {
    "daily_prices": ("trade_date", "security_id, trade_date",
                     "concat_ws('|', security_id, trade_date, open, high, low, close, change, volume, turnover, "
                     "transactions, prev_close, limit_up, limit_down, adj_factor, is_suspended, available_at)"),
    "corporate_actions": ("ex_date", "security_id, ex_date, action_type",
                          "concat_ws('|', id, security_id, ex_date, action_type, prev_close, ref_price, cash_dividend, "
                          "stock_dividend_ratio, available_at)"),
    "trading_restrictions": ("start_date", "security_id, restriction_type, start_date, source",
                             "concat_ws('|', security_id, restriction_type, start_date, end_date, announced_date, "
                             "source, available_at)"),
    "data_quality_issues": ("trade_date", "id",
                            "concat_ws('|', id, check_name, severity, security_id, trade_date, classification, "
                            "blocks_backtest, known_at, effective_at, detection_method)"),
    "market_indices": ("trade_date", "index_code, trade_date",
                       "concat_ws('|', index_code, trade_date, close, available_at)"),
}


# the one deliberate difference from the pre-guard version: quality issues enter the data version through the provenance
# view (declared datasets only, none derived from the restricted tables); every other table is byte-for-byte the same
_LEGACY_EXTRA = {"data_quality_issues": "AND dataset IN ('corporate_actions','daily_prices','market_indices','trading_restrictions') "
                                        "AND known_at <= :cut AND effective_at <= :cut"}  # and the window's last decision time


def _legacy_fingerprint(session, start, end):
    """The raw-SQL version from before the guard, kept only to prove the new one produces the same hashes."""
    from datetime import timedelta
    lo = start - timedelta(days=400)
    manifest = {}
    for tbl, (dcol, order, row) in _LEGACY.items():
        rows = session.execute(text(
            f"SELECT to_char({dcol}, 'YYYY-MM') AS m, count(*) AS n, "
            f"encode(sha256(convert_to(string_agg({row}, E'\\n' ORDER BY {order}), 'UTF8')), 'hex') AS h "
            f"FROM {tbl} WHERE {dcol} BETWEEN :lo AND :hi {_LEGACY_EXTRA.get(tbl, '')} GROUP BY 1 ORDER BY 1"),
            {"lo": lo, "hi": end, "cut": at_tpe(end, time(18, 0))}).all()
        manifest[tbl] = {m: f"{n}:{h}" for m, n, h in rows}
    rows = session.execute(text(
        "SELECT count(*), encode(sha256(convert_to(coalesce(string_agg(concat_ws('|', security_id, restriction_type, "
        "start_date, end_date, announced_date, source, available_at), E'\\n' ORDER BY security_id, restriction_type, "
        "start_date, source), ''), 'UTF8')), 'hex') FROM trading_restrictions "
        "WHERE start_date < :lo AND (end_date IS NULL OR end_date >= :lo)"), {"lo": lo}).one()
    manifest["trading_restrictions_overlapping"] = {"before": f"{rows[0]}:{rows[1]}"}
    sec = session.execute(text(
        "SELECT count(*), encode(sha256(convert_to(string_agg(concat_ws('|', id, code, market, security_type, "
        "status, listed_date, delisted_date), E'\\n' ORDER BY id), 'UTF8')), 'hex') FROM securities")).one()
    manifest["securities"] = {"all": f"{sec[0]}:{sec[1]}"}
    return manifest


def test_core_fingerprint_equals_the_raw_sql_version(engine, market):
    from datetime import timedelta

    from aqt.models import CorporateAction, DataQualityIssue, MarketIndex, TradingRestriction
    from aqt.models.base import utcnow
    from aqt.research.fingerprint import data_fingerprint
    d = market.dates[1]
    with session_scope(engine) as s:  # every table of the manifest holds something, so each hash is really compared
        sid = s.execute(select(func.min(DailyPrice.security_id))).scalar()
        s.add_all([
            TradingRestriction(security_id=sid, restriction_type="DISPOSITION", start_date=d, end_date=d + timedelta(days=9),
                               announced_date=d, source="t", available_at=at_tpe(d, time(18, 0))),
            TradingRestriction(security_id=sid, restriction_type="DISPOSITION", start_date=d - timedelta(days=500),
                               end_date=None, source="t2", available_at=at_tpe(d, time(18, 0))),
            DataQualityIssue(check_name="x", severity="WARN", dataset="daily_prices", security_id=sid, trade_date=d, detail={},
                             known_at=at_tpe(d, time(17, 45)), effective_at=at_tpe(d, time(17, 45))),
            DataQualityIssue(check_name="y", severity="WARN", dataset="institutional_trades", security_id=sid, trade_date=d,
                             detail={}, known_at=at_tpe(d, time(22, 15)), effective_at=at_tpe(d, time(22, 15))),
            MarketIndex(index_code="TEST", trade_date=d, name="t", close=1.5, source="t", available_at=at_tpe(d, time(18, 0))),
            CorporateAction(security_id=sid, ex_date=d, action_type="DIVIDEND", prev_close=10, ref_price=9, cash_dividend=1, source="t",
                            available_at=at_tpe(d, time(18, 0)))])
    with session_scope(engine) as s:
        new = data_fingerprint(s, market.dates[0], market.dates[3])["manifest"]
        old = _legacy_fingerprint(s, market.dates[0], market.dates[3])
    assert new == old
    assert all(new[k] for k in ('daily_prices', 'corporate_actions', 'trading_restrictions', 'data_quality_issues', 'market_indices'))
    assert new['trading_restrictions_overlapping']['before'].startswith('1:')


def test_fingerprint_runs_inside_research_without_raw_sql(engine, market):
    from aqt.research.fingerprint import data_fingerprint
    with session_scope(engine) as s, research_guard():
        assert data_fingerprint(s, market.dates[0], market.dates[3])["sha256"]


# ------------------------------------------------------------------ reproducible dependency baseline
def _lock(with_hashes=False):
    out, hashes, cur = {}, {}, None
    for line in open(os.path.join(BACKEND, "requirements.lock"), encoding="utf-8").read().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        txt = line.rstrip()
        if txt.endswith(chr(92)):  # a continuation line
            txt = txt[:-1].rstrip()
        m = re.fullmatch(r"([A-Za-z0-9_.-]+)==([A-Za-z0-9_.!+-]+)", txt)
        if m:
            cur = re.sub(r"[-_.]+", "-", m.group(1)).lower()
            out[cur], hashes[cur] = m.group(2), []
            continue
        h = re.fullmatch(r"--hash=sha256:([0-9a-f]{64})", txt.strip())
        assert h and cur, f"not an exact pin or a sha256 hash: {line}"
        hashes[cur].append(h.group(1))
    return (out, hashes) if with_hashes else out


def test_every_locked_package_carries_a_content_hash():
    pins, hashes = _lock(with_hashes=True)
    assert len(pins) >= 40 and all(len(v) >= 1 for v in hashes.values()), [k for k, v in hashes.items() if not v]


def test_lockfile_matches_the_environment_the_tests_run_in():
    from importlib import metadata
    lock = _lock()
    installed = {re.sub(r"[-_.]+", "-", d.metadata["Name"]).lower(): d.version for d in metadata.distributions()}
    base = {"pip", "setuptools", "wheel"}  # part of the pinned base image, not of the lock
    assert {k: v for k, v in installed.items() if k not in base} == lock


def test_dockerfile_pins_the_base_image_and_installs_with_the_lock():
    docker = open(os.path.join(BACKEND, "Dockerfile"), encoding="utf-8").read()
    assert re.search(r"^FROM python:3\.12-slim@sha256:[0-9a-f]{64}$", docker, re.M)
    assert "pip install --no-cache-dir --require-hashes -r requirements.lock" in docker
    assert "COPY pyproject.toml requirements.lock" in docker
    assert sys.version_info[:2] == (3, 12)
