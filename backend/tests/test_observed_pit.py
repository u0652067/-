"""Institutional data revised after its rule time must never reach a decision before it was observed."""
import gzip
import hashlib
import importlib.util
import json
import os
import re
from datetime import date, datetime, time

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text

from aqt.data import fundamentals, observed, pipeline, universe
from aqt.data.pit import at_tpe
from aqt.data.sources import twse
from aqt.db import session_scope
from aqt.models import InstitutionalTrade, Security
from aqt.research import dry_run, evaluation
from aqt.research.dataview import DataView
from aqt.research.engine import Backtester, BacktestConfig, run_backtest
from aqt.research.strategies import Strategy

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
    with session_scope(engine) as s:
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


def _probe(session, table):
    return session.execute(text(f"SELECT count(*) FROM {table}")).scalar()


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
        monkeypatch.setattr(DataView, "_pit_factors", lambda self, *a: _probe(s, table))
        _refused(lambda: view.history([1], 5), table)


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


def test_no_scanner_exists_yet_outside_the_guard():
    """ScanRun / StockScore are unused models. The first code that uses them has to come through this test."""
    hits = []
    for r, _, fs in os.walk(os.path.join(BACKEND, "aqt")):
        for f in fs:
            p = os.path.join(r, f)
            if f.endswith(".py") and "models" not in p and re.search(r"\b(ScanRun|StockScore|scan_runs|stock_scores)\b", open(p, encoding="utf-8").read()):
                hits.append(p)
    assert hits == []


def test_guard_ends_with_the_entry_point_and_does_not_block_operations(engine, market):
    with session_scope(engine) as s:
        with observed.research_guard():
            _refused(lambda: _probe(s, "margin_trades"), "margin_trades")
        assert _probe(s, "margin_trades") >= 0  # data API, quality checks and ingestion keep working


def test_missing_version_never_falls_back_to_current_value_or_rule_time(engine, fetcher, synthetic_market):
    """Stored row exists with available_at 16:30 and no response was received in time: no data, at any hour."""
    m = synthetic_market
    d = m.dates[0]
    pipeline.run_daily_update(engine, d, fetcher)
    with session_scope(engine) as s:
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
