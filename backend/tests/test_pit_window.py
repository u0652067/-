"""The data-date window of raw_payload_marker and observed_payloads (one contract: decision_at, since, as_of).

A marker that ignores the window is the highest id of the whole history: a legitimate, whitelisted payload about a date OUTSIDE the
window of a run (a future day, a day long before the lookback) would change the data version of that run. These tests fix that by
behaviour: payloads outside the window never change the marker, data_version, manifest or fingerprint; a payload inside does change
the marker. Missing, reversed, empty and mistyped ranges fail closed. The last block runs the PROPOSED database functions in the
disposable pytest database and compares them with the SQLAlchemy behaviour: it shows the SEMANTICS agree, not that any role or
privilege is enforced (C3 is not established by anything in this file). SYNTHETIC data only.
"""
from datetime import datetime, time, timedelta

import pytest
from sqlalchemy import text

from aqt.capability import DatasetNotAllowed, as_research_session
from aqt.data.pit import DECISION_TIME, at_tpe
from aqt.db import session_scope
from aqt.research.fingerprint import LOOKBACK_DAYS, data_fingerprint, fingerprint_window
from aqt.research.records import data_version
from tests.test_pit_cutoffs import _payload, market, research_api  # noqa: F401  (fixtures and the payload helper)

DEC = DECISION_TIME


def test_the_fingerprint_window_is_exactly_the_range_the_fingerprint_reads(market):
    start, end = market.dates[0], market.dates[3]
    since, as_of = fingerprint_window(start, end)
    assert as_of == end and since == start - timedelta(days=LOOKBACK_DAYS + 1)  # data_date > since  <=>  data_date >= start - lookback
    assert since < as_of


def test_a_whitelisted_payload_outside_the_window_never_changes_the_marker_the_data_version_the_manifest_or_the_hash(engine, market):
    start, end = market.dates[0], market.dates[3]
    since, as_of = fingerprint_window(start, end)
    cut = at_tpe(end, DEC)
    with session_scope(engine) as s:
        summary0, manifest0 = data_version(s, start, end)
        fp0 = data_fingerprint(s, start, end)
        marker0 = as_research_session(s).raw_payload_marker(cut, since, as_of)
    assert marker0 is None  # nothing fetched before the cutoff yet: the synthetic ingest rows were fetched "now"
    fetched_before_the_cutoff = cut - timedelta(hours=1)
    # all legitimate: right dataset, right source, 200, parsed OK, fetched BEFORE the cutoff, but about a date outside the window
    _payload(engine, end + timedelta(days=3), fetched_before_the_cutoff, tag="future data_date")
    _payload(engine, end + timedelta(days=1), fetched_before_the_cutoff, dataset="tpex_institutional", source="tpex", tag="future, tpex")
    _payload(engine, since, fetched_before_the_cutoff, tag="exactly at since: the range is open on this side")
    _payload(engine, since - timedelta(days=200), fetched_before_the_cutoff, tag="long before the lookback")
    with session_scope(engine) as s:
        summary1, manifest1 = data_version(s, start, end)
        fp1 = data_fingerprint(s, start, end)
        assert as_research_session(s).raw_payload_marker(cut, since, as_of) is None
    assert summary1 == summary0 and manifest1 == manifest0 and fp1 == fp0  # marker, version summary, manifest, hash: all unchanged
    # a payload about a date INSIDE the window, fetched before the cutoff, does change the marker and nothing else
    first_covered = _payload(engine, since + timedelta(days=1), fetched_before_the_cutoff, tag="first covered date")
    with session_scope(engine) as s:
        summary2, manifest2 = data_version(s, start, end)
        assert as_research_session(s).raw_payload_marker(cut, since, as_of) == first_covered
        assert summary2["max_raw_payload_id"] == first_covered and summary2["fingerprint_sha256"] == fp0["sha256"]
        assert manifest2 == manifest0
    inside = _payload(engine, market.dates[2], fetched_before_the_cutoff, tag="inside the window")
    last_covered = _payload(engine, end, fetched_before_the_cutoff, dataset="tpex_institutional", source="tpex", tag="the last covered date")
    with session_scope(engine) as s:
        assert as_research_session(s).raw_payload_marker(cut, since, as_of) == last_covered > inside > first_covered
    # and a later fetch of an in-window date still does not count for the earlier cutoff
    _payload(engine, market.dates[2], cut + timedelta(hours=5), tag="in-window revision, fetched after the cutoff")
    with session_scope(engine) as s:
        assert as_research_session(s).raw_payload_marker(cut, since, as_of) == last_covered


def test_an_earlier_window_does_not_see_a_payload_that_only_a_later_window_covers(engine, market):
    cut = at_tpe(market.dates[1], DEC)
    day3 = _payload(engine, market.dates[3], cut - timedelta(hours=1), tag="a later day, fetched early")
    with session_scope(engine) as s:
        r = as_research_session(s)
        assert r.raw_payload_marker(cut, market.dates[0] - timedelta(days=5), market.dates[1]) is None
        assert r.raw_payload_marker(cut, market.dates[0] - timedelta(days=5), market.dates[3]) == day3


_BAD_RANGES = {
    "since_missing": lambda d: (None, d),
    "as_of_missing": lambda d: (d - timedelta(days=5), None),
    "both_missing": lambda d: (None, None),
    "empty_range": lambda d: (d, d),
    "reversed_range": lambda d: (d + timedelta(days=1), d),
    "since_is_a_datetime": lambda d: (datetime(d.year, d.month, d.day, 12), d),
    "as_of_is_a_datetime": lambda d: (d - timedelta(days=5), datetime(d.year, d.month, d.day, 12)),
    "since_is_a_string": lambda d: (str(d - timedelta(days=5)), d),
    "as_of_is_a_string": lambda d: (d - timedelta(days=5), str(d)),
    "since_is_an_int": lambda d: (20261102, d),
    "as_of_is_an_int": lambda d: (d - timedelta(days=5), 20261102),
}


@pytest.mark.parametrize("case", sorted(_BAD_RANGES))
def test_a_missing_reversed_empty_or_mistyped_range_fails_closed_for_the_marker_and_for_observed_payloads(engine, market, case):
    d = market.dates[0]
    cut = at_tpe(d, DEC)
    since, as_of = _BAD_RANGES[case](d)
    with session_scope(engine) as s:
        r = as_research_session(s)
        with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
            r.raw_payload_marker(cut, since, as_of)
        with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
            r.observed_payloads("twse_institutional", since=since, as_of=as_of, decision_at=cut)


def test_the_range_arguments_are_required_not_defaulted(engine, market):
    with session_scope(engine) as s:
        r = as_research_session(s)
        with pytest.raises(TypeError):
            r.raw_payload_marker(at_tpe(market.dates[0], DEC))
        with pytest.raises(TypeError):
            r.raw_payload_marker(at_tpe(market.dates[0], DEC), market.dates[0] - timedelta(days=5))


def test_a_valid_range_is_accepted(engine, market):
    d = market.dates[0]
    with session_scope(engine) as s:
        r = as_research_session(s)
        assert r.raw_payload_marker(at_tpe(d, DEC), d - timedelta(days=5), d) is None
        assert r.observed_payloads("twse_institutional", since=d - timedelta(days=5), as_of=d, decision_at=at_tpe(d, DEC)) == []


# ------------------------------------------------------------------ the proposed database functions, same window semantics
def test_the_proposed_db_marker_and_observed_payloads_agree_with_the_application_on_windows__semantics_only(engine, market, research_api):
    """NOT a test of privileges or of any role: the function bodies run as the test database owner."""
    d = market.dates[0]
    cut = at_tpe(market.dates[3], DEC)
    since, as_of = fingerprint_window(market.dates[0], market.dates[3])
    ids = {
        "future": _payload(engine, market.dates[3] + timedelta(days=3), cut - timedelta(hours=1)),
        "at_since": _payload(engine, since, cut - timedelta(hours=1)),
        "old": _payload(engine, since - timedelta(days=100), cut - timedelta(hours=1)),
        "first": _payload(engine, since + timedelta(days=1), cut - timedelta(hours=1)),
        "inside": _payload(engine, market.dates[2], cut - timedelta(hours=1), dataset="tpex_institutional", source="tpex"),
        "late_inside": _payload(engine, market.dates[1], cut + timedelta(hours=3)),
    }
    windows = [(since, as_of), (since, market.dates[2]), (since, market.dates[1]), (market.dates[1], market.dates[3]),
               (since - timedelta(days=300), since + timedelta(days=1)), (market.dates[3], market.dates[3] + timedelta(days=9))]
    with session_scope(engine) as s:
        r = as_research_session(s)
        for sn, an in windows:
            for c in (cut, cut + timedelta(hours=4), at_tpe(market.dates[0], DEC)):
                app = r.raw_payload_marker(c, sn, an)
                db = s.execute(text("SELECT research_api.raw_payload_marker(:s, :a, :c)"), {"s": sn, "a": an, "c": c}).scalar()
                assert app == db, (sn, an, c)
                for ds in ("twse_institutional", "tpex_institutional"):
                    app_o = [x.id for x in r.observed_payloads(ds, since=sn, as_of=an, decision_at=c)]
                    db_o = [x[0] for x in s.execute(text("SELECT * FROM research_api.observed_payloads(:ds, :s, :a, :c)"),
                                                    {"ds": ds, "s": sn, "a": an, "c": c})]
                    assert app_o == db_o, (ds, sn, an, c)
        # the window itself, through the database function
        db_marker = lambda sn, an, c: s.execute(text("SELECT research_api.raw_payload_marker(:s,:a,:c)"), {"s": sn, "a": an, "c": c}).scalar()  # noqa: E731
        assert db_marker(since, as_of, cut) == ids["inside"]  # the future, at-since and old ones are outside; late_inside was fetched after
        assert ids["future"] != db_marker(since, as_of, cut)
