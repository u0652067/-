"""Research reads of raw_payloads and data_quality_issues: no direct door, one narrow reviewed door each.

SYNTHETIC data only. raw_payloads can hold the original responses of the restricted datasets, and quality issues can be
derived from them, so neither is on the research allowlist; research gets `ResearchSession.observed_payloads` /
`raw_payload_marker` and `quality_view()` instead.
"""
import gzip
import hashlib
import json
from datetime import datetime, time, timedelta, timezone

import pytest
from sqlalchemy import func, select, text, union

from aqt import capability as cap
from aqt.capability import DatasetNotAllowed, ResearchSession, as_research_session, guarded, quality_view
from aqt.data import pipeline, universe
from aqt.data.pit import at_tpe
from aqt.data.tradability import blocked_securities
from aqt.db import session_scope
from aqt.models import DailyPrice, DataQualityIssue, RawPayload, Security
from aqt.research.fingerprint import data_fingerprint

DECISION = time(18, 0)


@pytest.fixture()
def market(engine, fetcher, synthetic_market):
    for d in synthetic_market.dates[:4]:
        pipeline.run_daily_update(engine, d, fetcher)
    return synthetic_market


def _raw(engine, d, fetched_at, *, dataset="twse_institutional", source="twse", status=200, parse="OK", body=None):
    body = json.dumps(body or {"stat": "OK", "data": []}).encode()
    with engine.begin() as c:
        return c.execute(text(
            "INSERT INTO raw_payloads (source, dataset, url, params, data_date, fetched_at, http_status, sha256, "
            "content_gz, parse_status) VALUES (:src,:ds,'t','{}',:d,:f,:st,:h,:g,:ps) RETURNING id"),
            {"src": source, "ds": dataset, "d": d, "f": fetched_at, "st": status, "h": hashlib.sha256(body).hexdigest(),
             "g": gzip.compress(body), "ps": parse}).scalar()


# ------------------------------------------------------------------ 1. raw_payloads: no direct read, in any shape
def _shapes():
    ids = select(RawPayload.id)
    return {
        "plain": select(RawPayload),
        "column": select(RawPayload.content_gz),
        "aggregate": select(func.max(RawPayload.id)),
        "count": select(func.count()).select_from(RawPayload),
        "subquery_in_where": select(DailyPrice.security_id).where(DailyPrice.security_id.in_(ids)),
        "scalar_subquery": select(DailyPrice.security_id).where(DailyPrice.security_id == ids.scalar_subquery()),
        "cte": select(ids.cte("c")),
        "union": union(ids, select(DailyPrice.security_id)),
        "join": select(Security.id).join(RawPayload, RawPayload.id == Security.id),
        "table_object": select(RawPayload.__table__),
    }


@pytest.mark.parametrize("shape", sorted(_shapes()))
def test_raw_payloads_cannot_be_selected_directly_by_research(engine, market, shape):
    stmt = _shapes()[shape]
    with session_scope(engine) as s:
        r = as_research_session(s)
        for call in (lambda: r.execute(stmt), lambda: r.scalars(stmt), lambda: r.scalar(stmt)):
            with pytest.raises(DatasetNotAllowed, match="not on the research allowlist.*PIT revision-time risk"):
                call()


def test_raw_payloads_get_and_write_and_guarded_entries_are_refused_too(engine, market):
    @guarded
    def entry(session):
        return session.execute(select(RawPayload.id)).all()

    with session_scope(engine) as s:
        r = as_research_session(s)
        with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
            r.get(RawPayload, 1)
        with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
            r.add(RawPayload(source="x", dataset="y"))
        with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
            r.execute(RawPayload.__table__.delete())
        with pytest.raises(DatasetNotAllowed, match="not on the research allowlist"):
            entry(s)


def test_observed_payloads_returns_only_what_had_been_fetched_by_the_cutoff(engine, market):
    d = market.dates[0]
    a = _raw(engine, d, at_tpe(d, time(17, 45)))
    b = _raw(engine, d, at_tpe(d, time(22, 15)))
    _raw(engine, d, at_tpe(d, time(23, 0)), source="tpex")  # another source under the same tag: not this dataset
    _raw(engine, d, at_tpe(d, time(21, 0)), status=500)
    _raw(engine, d, at_tpe(d, time(21, 5)), parse="ERROR")
    since = d - timedelta(days=5)
    with session_scope(engine) as s:
        r = as_research_session(s)
        got = lambda t: [row.id for row in r.observed_payloads(  # noqa: E731
            "twse_institutional", since=since, as_of=d, decision_at=at_tpe(d, t))]
        assert got(time(17, 44)) == []
        assert got(time(17, 45)) == [a]
        assert got(time(22, 14)) == [a]
        assert got(time(22, 15)) == [b]
        for row in r.observed_payloads("twse_institutional", since=since, as_of=d, decision_at=at_tpe(d, time(23, 59))):
            assert row.fetched_at <= at_tpe(d, time(23, 59))


@pytest.mark.parametrize("dataset", ["twse_margin", "twse_valuation", "twse_quotes", "tpex_margin", "raw_payloads",
                                     "TWSE_INSTITUTIONAL", ""])
def test_observed_payloads_refuses_every_other_dataset(engine, market, dataset):
    d = market.dates[0]
    with session_scope(engine) as s:
        with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
            as_research_session(s).observed_payloads(dataset, since=d, as_of=d, decision_at=at_tpe(d, DECISION))


@pytest.mark.parametrize("cutoff", [None, datetime(2026, 1, 1, 12, 0)])
def test_observed_payloads_needs_an_aware_cutoff(engine, market, cutoff):
    d = market.dates[0]
    with session_scope(engine) as s:
        with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
            as_research_session(s).observed_payloads("twse_institutional", since=d, as_of=d, decision_at=cutoff)


def test_raw_payload_marker_is_only_a_number(engine, market):
    with session_scope(engine) as s:
        d = market.dates[3]
        v = as_research_session(s).raw_payload_marker(at_tpe(d, DECISION) + timedelta(days=400), d - timedelta(days=500), d)
        assert isinstance(v, (int, type(None)))


def test_the_narrow_interface_is_exactly_this_list__a_new_door_needs_a_review(engine):
    """A method added to ResearchSession is a new door. This list is the review gate."""
    public = {n for n in dir(ResearchSession) if not n.startswith("_")}
    assert public == {"execute", "scalars", "scalar", "get", "add", "add_all", "flush", "observed_payloads",
                      "raw_payload_marker"}


# ------------------------------------------------------------------ 2. data_quality_issues: provenance
def _issue(s, sid, d, *, dataset, known, effective=None, severity="ERROR", blocks=True, check="x"):
    s.add(DataQualityIssue(check_name=check, severity=severity, dataset=dataset, security_id=sid, trade_date=d, detail={},
                           blocks_backtest=blocks, known_at=known, effective_at=effective or known))


def _stock(s, d, n=0):
    return s.scalars(select(DailyPrice.security_id).join(Security, Security.id == DailyPrice.security_id)
                     .where(DailyPrice.trade_date == d, Security.security_type == "STOCK", DailyPrice.volume > 0,
                            DailyPrice.close.is_not(None))
                     .order_by(DailyPrice.security_id)).all()[n]


def test_quality_issues_cannot_be_selected_directly_by_research(engine, market):
    t = DataQualityIssue
    with session_scope(engine) as s:
        r = as_research_session(s)
        forged = select(t.__table__).subquery("research_quality_issues")  # same name, no token
        for stmt in (select(t), select(t.security_id), select(func.count()).select_from(t),
                     select(DailyPrice.security_id).where(DailyPrice.security_id.in_(select(t.security_id))),
                     select(forged.c.security_id)):
            with pytest.raises(DatasetNotAllowed, match="not on the research allowlist.*PIT revision-time risk"):
                r.execute(stmt)
        with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
            r.get(t, 1)
        with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
            r.add(t(check_name="x", severity="ERROR", dataset="daily_prices"))


def test_quality_issues_about_restricted_datasets_are_invisible_to_research(engine, market):
    d = market.dates[3]
    known = at_tpe(d, time(17, 0))
    with session_scope(engine) as s:
        sid, other = _stock(s, d, 0), _stock(s, d, 1)
        for ds in ("institutional_trades", "margin_trades", "valuations", "some_dataset_nobody_declared"):
            _issue(s, sid, d, dataset=ds, known=known)  # ERROR + blocks_backtest
            _issue(s, other, d, dataset=ds, known=known, blocks=False)  # ERROR only
    with session_scope(engine) as s:
        r = as_research_session(s)
        qi = quality_view(at_tpe(d, DECISION))
        assert r.execute(select(qi.c.id)).all() == []  # nothing derived from the restricted tables, nothing undeclared
        assert sid not in blocked_securities(s, d, at_tpe(d, DECISION))
        assert universe.build_universe(s, d, min_turnover=0, min_price=0).excluded.get(other) != "data_quality_error"


def test_a_declared_dataset_issue_still_works(engine, market):
    d = market.dates[3]
    with session_scope(engine) as s:
        blocking, erroring = _stock(s, d, 0), _stock(s, d, 1)
        _issue(s, blocking, d, dataset="daily_prices", known=at_tpe(d, time(17, 0)))
        _issue(s, erroring, d, dataset="daily_prices", known=at_tpe(d, time(17, 0)), blocks=False)
    with session_scope(engine) as s:
        assert blocked_securities(s, d, at_tpe(d, DECISION))[blocking] == "unexplained_price_anomaly"
        assert universe.build_universe(s, d, min_turnover=0, min_price=0).excluded[erroring] == "data_quality_error"


def test_a_flag_known_only_after_the_decision_does_not_touch_the_earlier_decision(engine, market):
    """The flag exists in the table, written later. The backtest of day d, decided at 18:00 of d, must not see it, and
    must see it from the moment it was known (never earlier, whatever trade_date it is about)."""
    d = market.dates[3]
    decision = at_tpe(d, DECISION)
    later = decision + timedelta(days=2)
    with session_scope(engine) as s:
        sid, other = _stock(s, d, 0), _stock(s, d, 1)
        _issue(s, sid, d, dataset="daily_prices", known=later)  # discovered two days after d, about d
        _issue(s, sid, d, dataset="daily_prices", known=decision - timedelta(hours=1), effective=later,
               check="effective_later")  # known earlier but only effective later: also not yet
        _issue(s, other, d, dataset="daily_prices", known=later, blocks=False)  # same for the universe's ERROR rule
    with session_scope(engine) as s:
        assert sid not in blocked_securities(s, d, decision)
        u = universe.build_universe(s, d, min_turnover=0, min_price=0)
        assert u.excluded.get(other) != "data_quality_error"
        assert as_research_session(s).execute(select(quality_view(decision).c.id)).all() == []
        assert sid in blocked_securities(s, d, later)  # from the moment it was known, it counts
        assert universe.build_universe(s, d, min_turnover=0, min_price=0, known_at=later).excluded[other] == "data_quality_error"


def test_the_data_version_ignores_restricted_derived_issues_and_sees_declared_ones(engine, market):
    d = market.dates[3]
    start, end = market.dates[0], market.dates[3]
    with session_scope(engine) as s:
        base = data_fingerprint(s, start, end)["sha256"]
        sid = _stock(s, d)
        _issue(s, sid, d, dataset="institutional_trades", known=at_tpe(d, time(17, 0)), check="institutional_sum_mismatch")
    with session_scope(engine) as s:
        assert data_fingerprint(s, start, end)["sha256"] == base  # not part of what a backtest can see
        _issue(s, sid, d, dataset="daily_prices", known=at_tpe(d, time(17, 0)), check="ohlc_inconsistent")
    with session_scope(engine) as s:
        assert data_fingerprint(s, start, end)["sha256"] != base


# ------------------------------------------------------------------ 3. the same-process trust boundary, as a hard limit
def test_untrusted_strategy_code_in_the_same_process_is_a_hard_limit__not_a_protected_case(engine, market):
    """`_session` is reachable by any code that asks, and from it the connection and every table. ResearchSession is a
    guard against mistakes by normal code, not a sandbox. Hard limit: code that is not trusted must not run in the same
    process as a Session. This test fails if that ever changes, so the documents get updated with it."""
    with session_scope(engine) as s:
        r = as_research_session(s)
        inner = r._session
        assert inner is s
        # what an untrusted strategy would get: the restricted table, through the real session
        from aqt.models import InstitutionalTrade
        with cap.research_guard():
            with pytest.raises(DatasetNotAllowed):  # the engine listener still refuses inside a research entry...
                inner.execute(select(InstitutionalTrade))
        # ...but only while the guard context is active: the guard is a contextvar, not a boundary
    doc = cap.__doc__
    assert "must not run in the same process" in doc and "separate runner" in doc


# ------------------------------------------------------------------ structural anti-regression: the forbidden set wins
def test_the_forbidden_set_wins_over_the_allowlist(engine, market, monkeypatch):
    """Adding a name back to RESEARCH_READ_TABLES must not reopen the hole."""
    monkeypatch.setattr(cap, "RESEARCH_READ_TABLES", frozenset(cap.RESEARCH_READ_TABLES | {"raw_payloads", "data_quality_issues"}))
    with session_scope(engine) as s:
        r = as_research_session(s)
        for model in (RawPayload, DataQualityIssue):
            for call in (lambda: r.execute(select(model)), lambda: r.scalars(select(model.id)), lambda: r.scalar(select(func.count()).select_from(model)),
                         lambda: r.get(model, 1)):
                with pytest.raises(DatasetNotAllowed, match="not on the research allowlist.*PIT revision-time risk"):
                    call()
        # the reviewed doors still work, because they do not go through the allowlist
        cut = at_tpe(market.dates[3], DECISION)
        d3 = market.dates[3]
        assert isinstance(r.raw_payload_marker(cut, d3 - timedelta(days=5), d3), (int, type(None)))
        r.execute(select(quality_view(cut).c.id)).all()


def test_forbidden_and_allowed_sets_are_disjoint_and_cover_the_known_holes():
    assert not (cap.RESEARCH_READ_TABLES & cap.RESEARCH_FORBIDDEN_TABLES)
    assert cap.RESEARCH_FORBIDDEN_TABLES >= set(cap.RESTRICTED_TABLES) | {"raw_payloads", "data_quality_issues"}
    assert not (cap.RESEARCH_WRITE_TABLES & cap.RESEARCH_FORBIDDEN_TABLES)
    assert not ({d for d in cap.RESEARCH_QUALITY_DATASETS} & (set(cap.RESTRICTED_TABLES) | {"raw_payloads", "data_quality_issues"}))


def test_the_forbidden_check_runs_before_the_allowlist_check_in_the_source():
    import inspect
    src = inspect.getsource(ResearchSession._check)
    assert src.index("RESEARCH_FORBIDDEN_TABLES") < src.index("RESEARCH_READ_TABLES")


# ------------------------------------------------------------------ the observed-data interface, vector by vector
def _body(total):
    return json.dumps({"stat": "OK", "fields": ["證券代號", "三大法人買賣超股數"], "data": [["2330", total]]}, ensure_ascii=False).encode()


def _insert_version(engine, d, fetched_at, body, *, dataset="twse_institutional", source="twse", sha=None):
    with engine.begin() as c:
        return c.execute(text(
            "INSERT INTO raw_payloads (source, dataset, url, params, data_date, fetched_at, http_status, sha256, "
            "content_gz, parse_status) VALUES (:src,:ds,'t','{}',:d,:f,200,:h,:g,'OK') RETURNING id"),
            {"src": source, "ds": dataset, "d": d, "f": fetched_at, "h": sha or hashlib.sha256(body).hexdigest(),
             "g": gzip.compress(body)}).scalar()


def test_the_2215_revision_never_reaches_a_1745_decision(engine, market):
    """source, endpoint (dataset), version time, cutoff and content hash, one by one."""
    d = market.dates[0]
    first, revised = _body("100"), _body("999,999")
    a = _insert_version(engine, d, at_tpe(d, time(17, 45)), first)
    b = _insert_version(engine, d, at_tpe(d, time(22, 15)), revised)
    wrong_source = _insert_version(engine, d, at_tpe(d, time(17, 50)), _body("1"), source="tpex")  # right endpoint tag, wrong source
    other_endpoint = _insert_version(engine, d, at_tpe(d, time(17, 50)), _body("2"), dataset="twse_margin")  # right source, wrong endpoint
    since = d - timedelta(days=3)
    with session_scope(engine) as s:
        r = as_research_session(s)
        at = lambda t: r.observed_payloads("twse_institutional", since=since, as_of=d, decision_at=at_tpe(d, t))  # noqa: E731
        for t in (time(17, 45), time(18, 0), time(22, 14, 59)):
            (row,) = at(t)
            assert row.id == a and row.fetched_at == at_tpe(d, time(17, 45))  # version time
            body = gzip.decompress(row.content_gz)
            assert body == first and b"999,999" not in body  # the revised value is not in what the 17:45 decision got
            assert hashlib.sha256(body).hexdigest() == row.sha256  # content hash
        assert at(time(17, 44)) == []  # before anything was fetched
        (row,) = at(time(22, 15))
        assert row.id == b and gzip.decompress(row.content_gz) == revised  # from 22:15 on the revision is the version
        for t in (time(17, 45), time(22, 15), time(23, 59)):
            assert {x.id for x in at(t)}.isdisjoint({wrong_source, other_endpoint})  # source and endpoint
        # a decision date earlier than the data date sees nothing of that day
        assert r.observed_payloads("twse_institutional", since=since, as_of=d - timedelta(days=1),
                                   decision_at=at_tpe(d, time(23, 59))) == []


def test_institutional_as_observed_gives_the_1745_value_at_1745_and_the_revision_after_2215(engine, market):
    from aqt.data import observed
    from aqt.data.sources import twse
    d = market.dates[0]
    with engine.begin() as c:  # the real (synthetic-market) response of that day; its own fetched_at is "now", so after every cutoff below
        first = json.loads(gzip.decompress(c.execute(text(
            "SELECT content_gz FROM raw_payloads WHERE dataset='twse_institutional' AND data_date=:d"), {"d": d}).scalar()))
    second = json.loads(json.dumps(first))
    k = [n for n, f in enumerate(second["fields"]) if "三大法人買賣超" in f][0]
    code = second["data"][0][0]
    before = int(twse.parse_institutional(first, d).records[0].total_net)
    second["data"][0][k] = "999,999"
    enc = lambda x: json.dumps(x, ensure_ascii=False).encode()  # noqa: E731
    _insert_version(engine, d, at_tpe(d, time(17, 45)), enc(first))
    _insert_version(engine, d, at_tpe(d, time(22, 15)), enc(second))
    with session_scope(engine) as s:
        sid = s.scalar(select(Security.id).where(Security.market == "TWSE", Security.code == code))
        got = lambda t: observed.institutional_as_observed(s, [sid], d, at_tpe(d, t)).query("d == @d").total_net.tolist()  # noqa: E731
        assert got(time(17, 44)) == [] and got(time(17, 45)) == [before] and got(time(22, 14)) == [before]
        assert got(time(22, 15)) == [999999] != [before]

def test_a_stored_response_that_does_not_match_its_hash_fails_closed(engine, market):
    from aqt.data import observed
    d = market.dates[0]
    _insert_version(engine, d, at_tpe(d, time(17, 45)), _body("100"), sha="0" * 64)
    with session_scope(engine) as s:
        sid = s.scalar(select(Security.id).where(Security.market == "TWSE").limit(1))
        with pytest.raises(ValueError, match="does not match its sha256"):
            observed.institutional_as_observed(s, [sid], d, at_tpe(d, time(23, 0)))
