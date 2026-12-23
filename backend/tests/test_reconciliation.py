"""A job killed mid-run: job_runs stays as it was, evidence decides, and only an audit event clears the day."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from aqt.data import pipeline, reconcile
from aqt.data.integrity import _verdict, run_integrity_check
from aqt.db import session_scope
from aqt.jobs.runtime import set_state
from aqt.models import JobRun
from aqt.research.engine import DataNotReady, check_readiness


class Killed(BaseException):
    """Stands in for the container being stopped: `except Exception` in job_run cannot see it."""


def _stuck_day(engine, fetcher, monkeypatch, d):
    pipeline.run_daily_update(engine, d, fetcher)

    def die(*a, **k):
        raise Killed()
    with monkeypatch.context() as mp:
        mp.setattr(pipeline, "compute_for_dates", die)
        with pytest.raises(Killed):
            pipeline.run_daily_update(engine, d, fetcher)
    with session_scope(engine) as s:
        job = s.query(JobRun).filter(JobRun.status == "RUNNING").one()
        return job.id


@pytest.fixture()
def stuck(engine, fetcher, synthetic_market, monkeypatch):
    m = synthetic_market
    monkeypatch.setattr(reconcile, "STALE_AFTER", timedelta(0))
    for d in m.dates[:3]:
        pipeline.run_daily_update(engine, d, fetcher)
    job = _stuck_day(engine, fetcher, monkeypatch, m.dates[3])
    pipeline.run_daily_update(engine, m.dates[4], fetcher)
    return job, m


def _job(engine, job):
    with engine.connect() as c:
        return tuple(c.execute(text("SELECT status, finished_at, result::text, error FROM job_runs WHERE id=:i"),
                               {"i": job}).one())


def test_killed_job_blocks_the_window_until_reconciled_and_job_runs_is_never_changed(engine, stuck, tmp_path):
    job, m = stuck
    before = _job(engine, job)
    assert before[0] == "RUNNING"
    rep = run_integrity_check(engine, m.dates[0], m.dates[4], str(tmp_path), sha_sample=5)
    assert [r["day"] for r in rep["rerunnable_days"]] == [str(m.dates[3])]
    assert rep["verdict"]["technical_backtest_ready"] is False

    out = reconcile.record(engine, job, "killed by a deployment; rows verified against payloads", "tester")
    assert out["outcome"] == "DATA_COMPLETE" and len(out["evidence_sha256"]) == 64
    assert _job(engine, job) == before  # no status was rewritten

    rep = run_integrity_check(engine, m.dates[0], m.dates[4], str(tmp_path), sha_sample=5)
    assert rep["rerunnable_days"] == [] and rep["reconciled_days"][0]["job_run_id"] == job
    assert not any("FAILED/PARTIAL" in g for g in rep["verdict"]["coverage"]["gaps"])
    assert rep["reconciled_days"][0]["executed_by"] == "tester"


def test_evidence_lists_every_dataset_and_is_read_only(engine, stuck):
    job, m = stuck
    ev = reconcile.verify_daily_job(engine, job)
    assert len(ev["datasets"]) == 8 and all(d["ok"] for d in ev["datasets"])
    assert all(d["sha256_verified"] and d["value_mismatches"] == 0 for d in ev["datasets"])
    assert ev["checks"]["earlier_success_on_the_same_day"] and ev["outcome"] == "DATA_COMPLETE"
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM job_reconciliations")).scalar() == 0


def test_a_changed_row_makes_the_outcome_incomplete_and_does_not_clear_the_day(engine, stuck, tmp_path):
    job, m = stuck
    with engine.begin() as c:
        c.execute(text("UPDATE daily_prices SET close = close + 1 WHERE trade_date=:d "
                       "AND security_id=(SELECT min(security_id) FROM daily_prices WHERE close IS NOT NULL)"), {"d": m.dates[3]})
    ev = reconcile.verify_daily_job(engine, job)
    assert ev["outcome"] == "DATA_INCOMPLETE" and sum(d["value_mismatches"] for d in ev["datasets"]) == 1
    assert reconcile.record(engine, job, "checked", "tester")["outcome"] == "DATA_INCOMPLETE"
    rep = run_integrity_check(engine, m.dates[0], m.dates[4], str(tmp_path), sha_sample=5)
    assert [r["job_run_id"] for r in rep["rerunnable_days"]] == [job]


def test_a_missing_payload_is_incomplete(engine, stuck):
    job, m = stuck
    with engine.begin() as c:
        c.execute(text("DELETE FROM margin_trades WHERE trade_date=:d"), {"d": m.dates[3]})
    assert reconcile.verify_daily_job(engine, job)["outcome"] == "DATA_INCOMPLETE"


def test_reconciliation_is_append_only(engine, stuck):
    job, _ = stuck
    reconcile.record(engine, job, "checked", "tester")
    for stmt in ("UPDATE job_reconciliations SET outcome='DATA_INCOMPLETE'", "DELETE FROM job_reconciliations",
                 "TRUNCATE job_reconciliations"):
        with pytest.raises(DBAPIError), engine.begin() as c:
            c.execute(text(stmt))


def test_only_stale_stuck_daily_updates_can_be_reconciled(engine, stuck, monkeypatch):
    job, _ = stuck
    with pytest.raises(reconcile.NotReconcilable, match="reason"):
        reconcile.record(engine, job, " ", "tester")
    monkeypatch.setattr(reconcile, "STALE_AFTER", timedelta(hours=2))
    with pytest.raises(reconcile.NotReconcilable, match="may still be running"):
        reconcile.verify_daily_job(engine, job)
    assert reconcile.verify_daily_job(engine, job, datetime.now(timezone.utc) + timedelta(hours=3))
    with engine.connect() as c:
        done = c.execute(text("SELECT id FROM job_runs WHERE status='SUCCESS' LIMIT 1")).scalar()
    with pytest.raises(reconcile.NotReconcilable, match="only a stuck"):
        reconcile.verify_daily_job(engine, done)


def test_a_new_stuck_job_on_a_reconciled_day_is_a_gap_again(engine, stuck, fetcher, monkeypatch, tmp_path):
    job, m = stuck
    reconcile.record(engine, job, "checked", "tester")
    second = None
    with monkeypatch.context() as mp:
        mp.setattr(pipeline, "compute_for_dates", lambda *a, **k: (_ for _ in ()).throw(Killed()))
        with pytest.raises(Killed):
            pipeline.run_daily_update(engine, m.dates[3], fetcher)
    with engine.connect() as c:
        second = c.execute(text("SELECT max(id) FROM job_runs WHERE status='RUNNING'")).scalar()
    rep = run_integrity_check(engine, m.dates[0], m.dates[4], str(tmp_path), sha_sample=5)
    assert second != job and [r["job_run_id"] for r in rep["rerunnable_days"]] == [second]


def _report(window, days=(), other_gap=False):
    return {"window": window, "quotes_by_year": [], "secondary_gaps": {}, "revenue_months": [],
            "unknown_weekdays": ["x"] if other_gap else [], "rerunnable_days": [{"day": d} for d in days],
            "raw_payloads": {"sha256_sample": {"mismatch": 0}}, "quality_review": [], "financials_pit": []}


def test_ready_through_stops_before_the_first_problem_day():
    v = _verdict(_report("2019-01-01..2026-11-04", ["2026-11-02"]))
    assert v["technical_backtest_ready"] is False and v["technical_ready_through"] == "2026-11-01"
    assert _verdict(_report("2019-01-01..2026-11-04"))["technical_ready_through"] == "2026-11-04"
    assert _verdict(_report("2026-11-02..2026-11-04", ["2026-11-02"]))["technical_ready_through"] is None
    assert _verdict(_report("2019-01-01..2026-11-04", other_gap=True))["technical_ready_through"] is None


def _readiness(engine, **kw):
    set_state(engine, "data_readiness", {"quality_status": "REVIEWED_WITH_EXCLUSIONS",
                                         "fundamental_backtest_ready": False, **kw})


def test_moving_the_check_forward_does_not_take_readiness_from_an_earlier_window(engine):
    """Regression: a stuck job on 2026-11-02 turned every backtest off once the check's end date passed it."""
    from datetime import date
    _readiness(engine, technical_backtest_ready=False, coverage_complete=False,
               technical_ready_through="2026-11-01", window="2019-01-01..2026-11-04")
    with session_scope(engine) as s:
        assert check_readiness(s, False, date(2026, 10, 31))
        assert check_readiness(s, False, date(2026, 11, 1))
        for end in (date(2026, 11, 2), date(2026, 11, 4), None):
            with pytest.raises(DataNotReady):
                check_readiness(s, False, end)


def test_readiness_stays_fail_closed_past_the_checked_window(engine):
    from datetime import date
    _readiness(engine, technical_backtest_ready=True, coverage_complete=True,
               technical_ready_through="2026-10-31", window="2019-01-01..2026-10-31")
    with session_scope(engine) as s:
        assert check_readiness(s, False, date(2026, 10, 31))
        with pytest.raises(DataNotReady, match="after the checked window"):
            check_readiness(s, False, date(2026, 11, 3))
    _readiness(engine, technical_backtest_ready=False, coverage_complete=False, window="2019-01-01..2026-10-31")
    with session_scope(engine) as s, pytest.raises(DataNotReady):
        check_readiness(s, False, date(2026, 1, 1))


def test_deployment_interrupted_job_keeps_backtests_unavailable_until_reconciled(engine, stuck, tmp_path):
    """Scheduler killed by a deployment -> job left RUNNING -> data complete but not yet reconciled -> unavailable."""
    job, m = stuck
    assert _job(engine, job)[0] == "RUNNING"
    day = m.dates[3]
    assert reconcile.verify_daily_job(engine, job)["outcome"] == "DATA_COMPLETE"  # complete is not yet reconciled

    def publish():
        rep = run_integrity_check(engine, m.dates[0], m.dates[4], str(tmp_path), sha_sample=5)
        rep.update(quotes_by_year=[], secondary_gaps={}, revenue_months=[], unknown_weekdays=[])  # short test window
        v = _verdict(rep)
        set_state(engine, "data_readiness", {
            "technical_backtest_ready": v["technical_backtest_ready"], "coverage_complete": v["coverage"]["complete"],
            "technical_ready_through": v["technical_ready_through"], "window": rep["window"],
            "quality_status": "REVIEWED_WITH_EXCLUSIONS", "fundamental_backtest_ready": False})

    publish()
    with session_scope(engine) as s:
        assert check_readiness(s, False, m.dates[2])  # days before the stuck one stay usable
        for end in (day, m.dates[4]):
            with pytest.raises(DataNotReady):
                check_readiness(s, False, end)
    reconcile.record(engine, job, "killed by a deployment", "tester")
    publish()
    with session_scope(engine) as s:
        assert check_readiness(s, False, day) and check_readiness(s, False, m.dates[4])


def test_scope_duplicates_and_omissions_are_reported(engine, stuck):
    job, m = stuck
    ev = reconcile.verify_daily_job(engine, job)
    assert ev["method"].startswith("Read-only") and ev["written_scope"]["rows_by_table"]["daily_prices"] > 0
    assert all(d["payload_duplicate_records"] == 0 and d["stored_duplicate_rows"] == 0 for d in ev["datasets"])
    with engine.begin() as c:
        c.execute(text("DELETE FROM valuations WHERE trade_date=:d AND security_id="
                       "(SELECT min(security_id) FROM valuations WHERE trade_date=:d)"), {"d": m.dates[3]})
    ev = reconcile.verify_daily_job(engine, job)
    assert ev["outcome"] == "DATA_INCOMPLETE"
    assert sum(len(d["in_payload_not_stored"]) for d in ev["datasets"]) == 1


def test_row_results_cover_every_row_with_hashes(engine, stuck):
    job, _ = stuck
    ev = reconcile.verify_daily_job(engine, job)
    assert ev["rows_compared"] == ev["rows_matching"] == sum(d["payload_records"] for d in ev["datasets"])
    r = ev["rows"][0]
    assert r["payload_sha256"] == r["stored_sha256"] and r["match"] and ev["method_version"]
    assert all(d["url"] and d["gz_bytes"] for d in ev["datasets"])


def _ledger(engine, job, path):
    ev = reconcile.verify_daily_job(engine, job)
    ev.pop("rows")
    return reconcile.ledger_append(str(path), ev, "a" * 64, "killed by a deployment", "tester", "commit")


def test_ledger_is_hash_chained_and_detects_edits_removal_and_reordering(engine, stuck, tmp_path):
    import json
    job, _ = stuck
    p = tmp_path / "ledger.jsonl"
    a, b = _ledger(engine, job, p), _ledger(engine, job, p)
    assert b["prev_entry_sha256"] == a["entry_sha256"] and a["entry_id"] != b["entry_id"]
    assert b["operator"] == "tester" and b["verified_at"] and b["method_version"] and b["tool_commit"] == "commit"
    assert b["status"].startswith("INTERIM") and reconcile.ledger_verify(str(p))["ok"]
    good = p.read_text(encoding="utf-8").splitlines()
    edited = json.loads(good[0]) | {"outcome": "DATA_INCOMPLETE"}
    for bad in ([json.dumps(edited), good[1]], [good[1]], [good[1], good[0]]):
        p.write_text("\n".join(bad) + "\n", encoding="utf-8")
        assert reconcile.ledger_verify(str(p))["ok"] is False
    with pytest.raises(reconcile.NotReconcilable, match="does not verify"):
        _ledger(engine, job, p)


def test_ledger_alone_never_makes_a_date_usable(engine, stuck, tmp_path):
    job, m = stuck
    _ledger(engine, job, tmp_path / "ledger.jsonl")
    rep = run_integrity_check(engine, m.dates[0], m.dates[4], str(tmp_path), sha_sample=5)
    assert [r["job_run_id"] for r in rep["rerunnable_days"]] == [job] and rep["reconciled_days"] == []
    assert rep["verdict"]["technical_backtest_ready"] is False


def test_same_evidence_cannot_be_recorded_twice(engine, stuck, monkeypatch):
    job, _ = stuck
    fixed = datetime.now(timezone.utc) + timedelta(hours=1)
    real = reconcile.verify_daily_job
    monkeypatch.setattr(reconcile, "verify_daily_job", lambda e, j: real(e, j, fixed))
    reconcile.record(engine, job, "checked", "tester")
    with pytest.raises(reconcile.NotReconcilable, match="already reconciled"):  # (integration: refused explicitly, before any write)
        reconcile.record(engine, job, "checked again", "tester")
    with pytest.raises(DBAPIError), engine.begin() as c:  # and the unique key on job + evidence hash is still a backstop in the database
        c.execute(text("INSERT INTO job_reconciliations (job_run_id, outcome, reason, method, method_version, verified_at, evidence, "
                       "evidence_sha256, executed_by) SELECT job_run_id, outcome, reason, method, method_version, verified_at, evidence, "
                       "evidence_sha256, executed_by FROM job_reconciliations"))


def test_incomplete_evidence_cannot_release_the_date(engine, stuck, tmp_path):
    job, m = stuck
    with engine.begin() as c:
        c.execute(text("DELETE FROM margin_trades WHERE trade_date=:d"), {"d": m.dates[3]})
    assert reconcile.record(engine, job, "checked", "tester")["outcome"] == "DATA_INCOMPLETE"
    rep = run_integrity_check(engine, m.dates[0], m.dates[4], str(tmp_path), sha_sample=5)
    assert rep["reconciled_days"] == [] and rep["verdict"]["technical_backtest_ready"] is False


def _rechain(entries):
    """Forge valid hashes, so each case below is caught by its own rule and not by a broken chain."""
    prev = None
    for i, e in enumerate(entries, 1):
        e.pop("entry_sha256", None)
        e.update(seq=i, prev_entry_sha256=prev)
        e["entry_sha256"] = prev = reconcile._entry_sha(e)
    return entries


def _write(path, entries):
    import json
    path.write_text("".join(json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n" for e in entries), encoding="utf-8")


@pytest.fixture()
def ledger(engine, stuck, tmp_path):
    import json
    job, _ = stuck
    p = tmp_path / "l.jsonl"
    for _i in range(3):
        _ledger(engine, job, p)
    assert reconcile.ledger_verify(str(p))["ok"]
    return p, [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]


def test_ledger_rejects_a_modified_middle_entry(ledger):
    p, e = ledger
    e[1]["outcome"] = "DATA_INCOMPLETE"
    _write(p, e)
    assert "content does not match" in str(reconcile.ledger_verify(str(p))["problems"])


def test_ledger_rejects_a_deleted_entry(ledger):
    p, e = ledger
    _write(p, [e[0], e[2]])
    assert "does not chain" in str(reconcile.ledger_verify(str(p))["problems"])


def test_ledger_rejects_a_wrong_previous_hash(ledger):
    p, e = ledger
    e[2]["prev_entry_sha256"] = "0" * 64
    e[2]["entry_sha256"] = reconcile._entry_sha(e[2])
    _write(p, e)
    assert "does not chain" in str(reconcile.ledger_verify(str(p))["problems"])


def test_ledger_rejects_a_duplicate_entry_id(ledger):
    p, e = ledger
    e[2]["entry_id"] = e[0]["entry_id"]
    _write(p, _rechain(e))
    out = reconcile.ledger_verify(str(p))
    assert out["ok"] is False and "duplicate" in str(out["problems"])


@pytest.mark.parametrize("status", ["DATABASE_RECONCILED", "APPROVED", "", None])
def test_ledger_rejects_an_illegal_status(ledger, status):
    p, e = ledger
    e[1]["status"] = status
    _write(p, _rechain(e))
    out = reconcile.ledger_verify(str(p))
    assert out["ok"] is False and "illegal status" in str(out["problems"])


def test_ledger_rejects_an_illegal_outcome_and_a_legacy_entry_after_the_first_line(ledger):
    p, e = ledger
    e[1]["outcome"] = "RECONCILED"
    _write(p, _rechain(e))
    assert "illegal outcome" in str(reconcile.ledger_verify(str(p))["problems"])
    e[1]["outcome"] = "DATA_COMPLETE"
    e[2].pop("format")
    _write(p, _rechain(e))
    assert "legacy entry" in str(reconcile.ledger_verify(str(p))["problems"])


def test_reconciliation_never_lets_data_in_before_it_was_known(engine, stuck):
    """Readiness says whether a run may start. What a run can read is still limited by available_at / known_at."""
    from datetime import time

    from aqt.data.pit import at_tpe
    from aqt.data.tradability import blocked_securities
    from aqt.models import DataQualityIssue, Security
    from aqt.research.dataview import DataView
    job, m = stuck
    day = m.dates[3]
    q = ("SELECT count(*), max(available_at) FROM {t} WHERE trade_date=:d")
    tables = ("daily_prices", "institutional_trades", "margin_trades", "valuations")

    def stamps():
        with engine.connect() as c:
            return [tuple(c.execute(text(q.format(t=t)), {"d": day}).one()) for t in tables] + [
                tuple(c.execute(text("SELECT count(*), max(known_at), max(effective_at) FROM data_quality_issues")).one())]
    before = stamps()
    with session_scope(engine) as s:
        sid = s.execute(text("SELECT min(security_id) FROM daily_prices WHERE close IS NOT NULL")).scalar()
        s.add(DataQualityIssue(check_name="manual", severity="ERROR", dataset="daily_prices", security_id=sid,
                               trade_date=day, detail={}, blocks_backtest=True, classification="X",
                               known_at=at_tpe(day, time(20, 0)), effective_at=at_tpe(day, time(20, 0)),
                               detection_method="POST_HOC_MANUAL"))
    before = stamps()
    reconcile.record(engine, job, "checked", "tester")
    assert stamps() == before  # recording changes no availability stamp
    with engine.begin() as c:
        c.execute(text("UPDATE daily_prices SET available_at=:t WHERE trade_date=:d"),
                  {"t": at_tpe(day, time(19, 0)), "d": day})
    with session_scope(engine) as s:
        early = DataView(s, day, time(18, 0))
        assert day not in set(early.history([sid], 5)["d"])  # 18:00 decision cannot see a 19:00 price
        assert day in set(DataView(s, day, time(19, 0)).history([sid], 5)["d"])
        assert sid not in blocked_securities(s, day, at_tpe(day, time(18, 0)), include_upcoming=False)
        assert sid in blocked_securities(s, day, at_tpe(day, time(20, 30)), include_upcoming=False)
    assert not any(hasattr(DataView, n) for n in ("institutional", "margin", "valuations"))  # not readable at all
