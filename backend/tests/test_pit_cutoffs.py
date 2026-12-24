"""Time cut-offs of the research reads of raw_payloads and data_quality_issues, tested by behaviour, not by SQL strings.

Same data day, an EARLY and a LATE (or revised) payload / quality flag. The late one must not change what an earlier
decision gets: observed_payloads, raw_payload_marker, the data fingerprint and data version, build_universe, blocked_securities.
A missing cutoff, a naive datetime or a dataset/source outside the whitelist must fail closed.

The last block runs the function bodies of the PROPOSED database-side interface (alembic/proposed/0005c_research_api.py) in
the disposable pytest database and compares them with the SQLAlchemy behaviour. That shows the SEMANTICS agree. It does NOT
show that a database role or privilege is enforced anywhere: nothing is applied outside this throw-away test database, and
the role/privilege layer (C3) is not established by any test in this file. SYNTHETIC data only.
"""
import ast
import gzip
import hashlib
import importlib.util
import json
import os
from datetime import datetime, time, timedelta, timezone

import pytest
from sqlalchemy import select, text

from aqt import capability as cap
from aqt.capability import DatasetNotAllowed, as_research_session, quality_view
from aqt.data import pipeline, tradability, universe
from aqt.data.pit import DECISION_TIME, at_tpe
from aqt.data.tradability import blocked_securities
from aqt.db import session_scope
from aqt.models import DailyPrice, DataQualityIssue, Security
from aqt.research import fingerprint as fp_module
from aqt.research.fingerprint import data_fingerprint
from aqt.research.records import data_version

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEC = DECISION_TIME  # 18:00


@pytest.fixture()
def market(engine, fetcher, synthetic_market):
    for d in synthetic_market.dates[:4]:
        pipeline.run_daily_update(engine, d, fetcher)
    return synthetic_market


def _payload(engine, d, fetched_at, *, dataset="twse_institutional", source="twse", status=200, parse="OK", tag="x"):
    body = json.dumps({"stat": "OK", "tag": tag}).encode()
    with engine.begin() as c:
        return c.execute(text(
            "INSERT INTO raw_payloads (source, dataset, url, params, data_date, fetched_at, http_status, sha256, content_gz, "
            "parse_status) VALUES (:src,:ds,'t','{}',:d,:f,:st,:h,:g,:ps) RETURNING id"),
            {"src": source, "ds": dataset, "d": d, "f": fetched_at, "st": status, "h": hashlib.sha256(body).hexdigest(),
             "g": gzip.compress(body), "ps": parse}).scalar()


def _flag(s, sid, d, *, known, effective=None, dataset="daily_prices", severity="ERROR", blocks=True, check="c"):
    s.add(DataQualityIssue(check_name=check, severity=severity, dataset=dataset, security_id=sid, trade_date=d, detail={},
                           blocks_backtest=blocks, known_at=known, effective_at=effective or known))


def _stock(s, d, n=0):
    return s.scalars(select(DailyPrice.security_id).join(Security, Security.id == DailyPrice.security_id)
                     .where(DailyPrice.trade_date == d, Security.security_type == "STOCK", DailyPrice.volume > 0,
                            DailyPrice.close.is_not(None)).order_by(DailyPrice.security_id)).all()[n]


# ------------------------------------------------------------------ raw_payload_marker
def test_a_later_or_revised_payload_never_changes_the_marker_of_an_earlier_decision(engine, market):
    d = market.dates[0]
    cut = at_tpe(d, DEC)
    early = _payload(engine, d, at_tpe(d, time(17, 45)), tag="first")
    with session_scope(engine) as s:
        assert as_research_session(s).raw_payload_marker(cut, d - timedelta(days=5), d) == early
    revised = _payload(engine, d, at_tpe(d, time(22, 15)), tag="revised")  # same day, fetched after the decision
    next_day = _payload(engine, market.dates[1], at_tpe(market.dates[1], time(9, 0)))  # a later day, fetched later
    with session_scope(engine) as s:
        r = as_research_session(s)
        since = d - timedelta(days=5)
        assert r.raw_payload_marker(cut, since, d) == early  # unchanged by anything fetched after the decision
        assert r.raw_payload_marker(at_tpe(d, time(22, 14)), since, d) == early
        assert r.raw_payload_marker(at_tpe(d, time(22, 15)), since, d) == revised  # from 22:15 on the revision counts
        assert r.raw_payload_marker(at_tpe(market.dates[1], time(9, 0)), since, market.dates[1]) == next_day
        assert r.raw_payload_marker(at_tpe(market.dates[1], time(9, 0)), since, d) == revised  # the next day is outside as_of=d


def test_the_marker_counts_only_the_whitelisted_datasets_sources_and_successful_payloads(engine, market):
    d = market.dates[0]
    cut = at_tpe(d, DEC)
    good = _payload(engine, d, at_tpe(d, time(17, 45)))
    # all of these have a higher id and were fetched BEFORE the cutoff, and none may count
    _payload(engine, d, at_tpe(d, time(17, 50)), source="tpex")  # right endpoint tag, wrong source
    _payload(engine, d, at_tpe(d, time(17, 51)), dataset="twse_margin")  # right source, other endpoint
    _payload(engine, d, at_tpe(d, time(17, 52)), dataset="tpex_valuation", source="tpex")
    _payload(engine, d, at_tpe(d, time(17, 53)), status=500)
    _payload(engine, d, at_tpe(d, time(17, 54)), parse="ERROR")
    with session_scope(engine) as s:
        assert as_research_session(s).raw_payload_marker(cut, d - timedelta(days=5), d) == good


@pytest.mark.parametrize("bad", [None, datetime(2026, 11, 2, 18, 0), "2026-11-02T18:00:00+08:00", 0])
def test_the_marker_fails_closed_without_a_proper_cutoff(engine, market, bad):
    d = market.dates[0]
    with session_scope(engine) as s:
        with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
            as_research_session(s).raw_payload_marker(bad, d - timedelta(days=5), d)


@pytest.mark.parametrize("bad", [None, datetime(2026, 11, 2, 18, 0), "2026-11-02T18:00:00+08:00"])
def test_the_quality_view_fails_closed_without_a_proper_cutoff(bad):
    with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
        quality_view(bad)


def test_quality_view_takes_its_cutoff_as_a_required_argument():
    import inspect
    assert inspect.signature(quality_view).parameters["known_at"].default is inspect.Parameter.empty
    with pytest.raises(TypeError):
        quality_view()


# ------------------------------------------------------------------ the data version and the fingerprint
def test_a_later_payload_or_flag_does_not_change_the_data_version_of_an_earlier_window_but_an_earlier_one_does(engine, market):
    start, end = market.dates[0], market.dates[3]
    last_decision = at_tpe(end, DEC)
    with session_scope(engine) as s:
        sid = _stock(s, market.dates[1])
        summary0, manifest0 = data_version(s, start, end)
        fp0 = data_fingerprint(s, start, end)["sha256"]
    assert summary0["fingerprint_sha256"] == fp0
    # --- LATE: learned after the last decision time of the window
    _payload(engine, end, last_decision + timedelta(hours=4), tag="late payload for the last day")
    _payload(engine, market.dates[1], last_decision + timedelta(days=2), tag="revision of an early day, fetched much later")
    with session_scope(engine) as s:
        _flag(s, sid, market.dates[1], known=last_decision + timedelta(days=3), check="late discovery about an early day")
        _flag(s, sid, market.dates[2], known=last_decision - timedelta(hours=5), effective=last_decision + timedelta(seconds=1),
              check="known before, in effect after")
    with session_scope(engine) as s:
        summary1, manifest1 = data_version(s, start, end)
        assert data_fingerprint(s, start, end)["sha256"] == fp0
        assert summary1 == summary0 and manifest1 == manifest0  # incl. max_raw_payload_id
        assert summary1["max_raw_payload_id"] == summary0["max_raw_payload_id"]
    # --- EARLY: known before the cutoff, so it IS part of the version (the cutoff is not a constant 'ignore everything')
    early_payload = _payload(engine, end, last_decision - timedelta(hours=1), tag="early payload")
    with session_scope(engine) as s:
        summary2, _ = data_version(s, start, end)
        assert summary2["max_raw_payload_id"] == early_payload != summary0["max_raw_payload_id"]
        _flag(s, sid, market.dates[1], known=last_decision - timedelta(hours=1), check="early discovery")
    with session_scope(engine) as s:
        assert data_fingerprint(s, start, end)["sha256"] != fp0


def test_a_flag_about_a_restricted_dataset_never_changes_the_data_version(engine, market):
    start, end = market.dates[0], market.dates[3]
    with session_scope(engine) as s:
        sid = _stock(s, market.dates[1])
        fp0 = data_fingerprint(s, start, end)["sha256"]
        _flag(s, sid, market.dates[1], known=at_tpe(market.dates[1], time(17, 0)), dataset="institutional_trades")
        _flag(s, sid, market.dates[1], known=at_tpe(market.dates[1], time(17, 0)), dataset="a_dataset_nobody_declared")
    with session_scope(engine) as s:
        assert data_fingerprint(s, start, end)["sha256"] == fp0


# ------------------------------------------------------------------ universe and tradability: early vs late / revised flag
def test_a_late_revision_of_a_flag_does_not_change_an_earlier_universe_or_tradability(engine, market):
    d = market.dates[3]
    decision = at_tpe(d, DEC)
    with session_scope(engine) as s:
        a, b = _stock(s, d, 0), _stock(s, d, 1)
        # a: a harmless WARN at 17:45 (not blocking), 'revised' at 22:15 into a blocking ERROR. b: the same for the universe's ERROR rule.
        _flag(s, a, d, known=at_tpe(d, time(17, 45)), severity="WARN", blocks=False, check="early")
        _flag(s, a, d, known=at_tpe(d, time(22, 15)), severity="ERROR", blocks=True, check="revised")
        _flag(s, b, d, known=at_tpe(d, time(17, 45)), severity="WARN", blocks=False, check="early")
        _flag(s, b, d, known=at_tpe(d, time(22, 15)), severity="ERROR", blocks=False, check="revised")
    with session_scope(engine) as s:
        before_u = universe.build_universe(s, d, min_turnover=0, min_price=0)
        assert a not in blocked_securities(s, d, decision)  # the 22:15 revision is not visible at 18:00
        assert before_u.excluded.get(b) != "data_quality_error"
        assert a not in blocked_securities(s, d, at_tpe(d, time(22, 14)))
        assert a in blocked_securities(s, d, at_tpe(d, time(22, 15)))  # from the moment it was known, it counts
        after_u = universe.build_universe(s, d, min_turnover=0, min_price=0, known_at=at_tpe(d, time(22, 15)))
        assert after_u.excluded[b] == "data_quality_error"


# ------------------------------------------------------------------ every research call site passes a cutoff
def test_every_research_call_site_of_the_quality_view_passes_a_cutoff(engine, market, monkeypatch):
    seen = []
    real = quality_view

    def spy(known_at):
        seen.append((known_at, known_at.tzinfo is not None))
        return real(known_at)
    for mod in (universe, tradability, fp_module):
        monkeypatch.setattr(mod, "quality_view", spy)
    d, start, end = market.dates[3], market.dates[0], market.dates[3]
    with session_scope(engine) as s:
        universe.build_universe(s, d)
        blocked_securities(s, d, at_tpe(d, DEC))
        data_fingerprint(s, start, end)
        data_version(s, start, end)
    assert len(seen) >= 5 and all(ok for _, ok in seen)
    assert {k for k, _ in seen} == {at_tpe(d, DEC)}  # all four calls are about the same decision time here


def test_no_module_calls_the_quality_view_or_the_marker_without_a_cutoff():
    pkg = os.path.join(BACKEND, "aqt")
    offenders = []
    for root, _, files in os.walk(pkg):
        for f in files:
            if f.endswith(".py"):
                path = os.path.join(root, f)
                for node in ast.walk(ast.parse(open(path, encoding="utf-8").read())):
                    if isinstance(node, ast.Call):
                        name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
                        if name in ("quality_view", "raw_payload_marker"):
                            args = list(node.args) + [k.value for k in node.keywords]
                            if not args or (isinstance(args[0], ast.Constant) and args[0].value is None):
                                offenders.append(f"{os.path.relpath(path, pkg)}:{node.lineno}")
    assert not offenders, offenders


# ------------------------------------------------------------------ the proposed database-side functions: same semantics
def _proposal():
    spec = importlib.util.spec_from_file_location("p0005c", os.path.join(BACKEND, "alembic", "proposed", "0005c_research_api.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def research_api(engine):
    """The proposal's function bodies, created in the disposable test database only, dropped afterwards."""
    prop = _proposal()
    with engine.begin() as c:
        c.exec_driver_sql("CREATE SCHEMA research_api")
        for ddl in (prop.OBSERVED, prop.MARKER, prop.QUALITY):
            c.exec_driver_sql(ddl)
    try:
        yield
    finally:
        with engine.begin() as c:
            c.exec_driver_sql("DROP SCHEMA IF EXISTS research_api CASCADE")


def test_the_proposed_db_functions_agree_with_the_sqlalchemy_behaviour_on_every_cutoff__semantics_only(engine, market, research_api):
    """NOT a test of privileges or of any role: it executes the proposal's function bodies as the test database owner."""
    d = market.dates[0]
    since = d - timedelta(days=5)
    ids = {
        "early": _payload(engine, d, at_tpe(d, time(17, 45)), tag="early"),
        "revised": _payload(engine, d, at_tpe(d, time(22, 15)), tag="revised"),
        "next_day": _payload(engine, market.dates[1], at_tpe(market.dates[1], time(9, 0)), tag="next"),
        "wrong_source": _payload(engine, d, at_tpe(d, time(17, 50)), source="tpex", tag="ws"),
        "other_endpoint": _payload(engine, d, at_tpe(d, time(17, 51)), dataset="twse_margin", tag="oe"),
        "http500": _payload(engine, d, at_tpe(d, time(17, 52)), status=500, tag="500"),
        "parse_error": _payload(engine, d, at_tpe(d, time(17, 53)), parse="ERROR", tag="pe"),
        "tpex": _payload(engine, d, at_tpe(d, time(17, 55)), dataset="tpex_institutional", source="tpex", tag="tp"),
    }
    with session_scope(engine) as s:
        sid = _stock(s, d)
        for known, ds, chk in ((at_tpe(d, time(17, 0)), "daily_prices", "e1"), (at_tpe(d, time(22, 0)), "daily_prices", "late"),
                               (at_tpe(d, time(17, 0)), "institutional_trades", "restricted"),
                               (at_tpe(d, time(17, 0)), "undeclared", "undeclared"),
                               (at_tpe(d, time(17, 0)), "market_indices", "mi")):
            _flag(s, sid, d, known=known, dataset=ds, check=chk)
        _flag(s, sid, d, known=at_tpe(d, time(17, 0)), effective=at_tpe(d, time(23, 0)), check="known_early_effective_late")
    cutoffs = [at_tpe(d, t) for t in (time(0, 0), time(17, 44), time(17, 45), time(17, 54), time(18, 0), time(22, 14), time(22, 15), time(23, 30))]
    cutoffs.append(at_tpe(market.dates[1], time(9, 0)))
    cutoffs.append(datetime(2099, 1, 1, tzinfo=timezone.utc))
    with session_scope(engine) as s:
        r = as_research_session(s)
        for cut in cutoffs:
            for ds in ("twse_institutional", "tpex_institutional"):
                app = [x.id for x in r.observed_payloads(ds, since=since, as_of=market.dates[1], decision_at=cut)]
                db = [x[0] for x in s.execute(text("SELECT * FROM research_api.observed_payloads(:ds, :since, :asof, :cut)"),
                                              {"ds": ds, "since": since, "asof": market.dates[1], "cut": cut})]
                assert app == db, (ds, cut)
            assert r.raw_payload_marker(cut, since, market.dates[1]) == s.execute(
                text("SELECT research_api.raw_payload_marker(:since, :asof, :cut)"), {"since": since, "asof": market.dates[1], "cut": cut}).scalar(), cut
            qi = quality_view(cut)
            app_q = sorted(x for (x,) in r.execute(select(qi.c.id)))
            db_q = sorted(x[0] for x in s.execute(text("SELECT id FROM research_api.quality_issues(:cut)"), {"cut": cut}))
            assert app_q == db_q, cut
        # the early/late behaviour itself, through the database functions
        assert s.execute(text("SELECT research_api.raw_payload_marker(:s, :a, :c)"), {"s": since, "a": market.dates[1], "c": at_tpe(d, DEC)}).scalar() == max(ids["early"], ids["tpex"])
        assert ids["revised"] not in [x[0] for x in s.execute(text("SELECT * FROM research_api.observed_payloads('twse_institutional', :s, :a, :c)"),
                                                              {"s": since, "a": market.dates[1], "c": at_tpe(d, DEC)})]


@pytest.mark.parametrize("sql", [
    "SELECT * FROM research_api.observed_payloads('twse_institutional', DATE '2026-01-01', DATE '2026-12-31', NULL)",
    "SELECT research_api.raw_payload_marker(DATE '2026-01-01', DATE '2026-12-31', NULL)",
    "SELECT research_api.raw_payload_marker(NULL, DATE '2026-12-31', now())",
    "SELECT research_api.raw_payload_marker(DATE '2026-01-01', NULL, now())",
    "SELECT research_api.raw_payload_marker(DATE '2026-12-31', DATE '2026-01-01', now())",
    "SELECT research_api.raw_payload_marker(DATE '2026-01-01', DATE '2026-01-01', now())",
    "SELECT * FROM research_api.observed_payloads('twse_institutional', NULL, DATE '2026-12-31', now())",
    "SELECT * FROM research_api.observed_payloads('twse_institutional', DATE '2026-12-31', DATE '2026-01-01', now())",
    "SELECT * FROM research_api.quality_issues(NULL)",
    "SELECT * FROM research_api.observed_payloads('twse_margin', DATE '2026-01-01', DATE '2026-12-31', now())",
    "SELECT * FROM research_api.observed_payloads('raw_payloads', DATE '2026-01-01', DATE '2026-12-31', now())",
    "SELECT * FROM research_api.observed_payloads(NULL, DATE '2026-01-01', DATE '2026-12-31', now())",
])
def test_the_proposed_db_functions_refuse_a_missing_cutoff_and_a_dataset_outside_the_whitelist__semantics_only(engine, research_api, sql):
    with pytest.raises(Exception, match="PIT revision-time risk"):
        with engine.connect() as c:
            c.exec_driver_sql(sql).all()
