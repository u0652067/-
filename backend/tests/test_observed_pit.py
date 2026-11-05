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

from aqt.data import observed, pipeline
from aqt.data.pit import at_tpe
from aqt.data.sources import twse
from aqt.db import session_scope
from aqt.models import InstitutionalTrade, Security
from aqt.research.dataview import DataView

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
