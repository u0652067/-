"""INTEGRATION ONLY: review tests for the reconciliation of a job that never reported an end state (the 2026-11-02 daily_update).

What these tests establish, in a throw-away database, with SYNTHETIC data and the real code of PR #9 on top of PR #7, PIT and PR #8:

  * a reconciliation appends exactly ONE immutable row and changes nothing else: every other table keeps its row count and its
    content hash (table_audit), job_runs keeps its RUNNING row, and the SQL issued is SELECTs plus one INSERT
  * the database rejects UPDATE, DELETE and TRUNCATE of the audit rows (job_reconciliations, raw_payloads); the gap that job_runs has
    no such trigger is shown as it is
  * a second record of the same job is refused, also under concurrency, also from the command line, and writes nothing
  * the readiness truth table: when a date is usable and when it is not
  * the command line and the scheduler can only append the reconciliation: nothing else imports the reconciliation module, the module
    contains no UPDATE/DELETE/TRUNCATE, and the read-only path writes nothing

Set AQT_REVIEW_EVIDENCE_DIR to a directory (mounted into the test container) to also keep the evidence as JSON files.
"""
import ast
import hashlib
import json
import os
import re
import threading
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError

from aqt import cli
from aqt.data import pipeline, reconcile
from aqt.data.integrity import _verdict, run_integrity_check
from aqt.db import session_scope
from aqt.jobs.runtime import set_state
from aqt.models import DataQualityIssue
from aqt.research.engine import DataNotReady, check_readiness
from aqt.table_audit import audit_tables, compare
from tests.test_reconciliation import Killed, stuck  # noqa: F401  (the fixture and the stand-in for a stopped container)

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVIDENCE = os.environ.get("AQT_REVIEW_EVIDENCE_DIR")


def keep(name: str, data) -> None:
    if EVIDENCE:
        os.makedirs(EVIDENCE, exist_ok=True)
        with open(os.path.join(EVIDENCE, name), "w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1, default=str, sort_keys=True)


def slim(audit: dict) -> dict:
    return {t: {"rows": v["rows"], "content_hash": v.get("content_hash")} for t, v in sorted(audit.items())}


def job_row(engine, job):
    with engine.connect() as c:
        return tuple(str(x) for x in c.execute(text("SELECT id, job_name, status, started_at, finished_at, params::text, result::text, error "
                                                    "FROM job_runs WHERE id=:i"), {"i": job}).one())


def count(engine, table):
    with engine.connect() as c:
        return c.execute(text(f"SELECT count(*) FROM {table}")).scalar()


# ------------------------------------------------------------------ the shape of the record and the effect of writing it
def test_the_stuck_job_is_identified_and_its_scope_is_listed(engine, stuck):
    job, m = stuck
    ev = reconcile.verify_daily_job(engine, job)
    ident = {"job_run_id": job, "job_name": "daily_update", "status_in_job_runs": ev["job_status_in_job_runs"], "data_date": ev["data_date"],
             "started_at": ev["started_at"], "result_in_job_runs": ev["job_result_in_job_runs"], "same_day_jobs": ev["same_day_jobs"],
             "datasets": [{k: d.get(k) for k in ("dataset", "ok", "raw_payload_id", "payload_records", "stored_rows", "value_mismatches", "sha256", "sha256_verified")}
                          for d in ev["datasets"]],
             "written_scope_rows_by_table": ev["written_scope"]["rows_by_table"], "checks": ev["checks"], "outcome": ev["outcome"],
             "rows_compared": ev["rows_compared"], "rows_sha256": ev["rows_sha256"]}
    keep("sandbox_job_identity_and_scope.json", ident)
    assert ident["status_in_job_runs"] == "RUNNING" and ident["data_date"] == str(m.dates[3])
    assert len(ident["datasets"]) == 8 and all(d["ok"] and d["sha256_verified"] for d in ident["datasets"])
    assert ev["rows_compared"] == ev["rows_matching"] > 0 and ev["written_scope"]["rows_by_table"]["daily_prices"] > 0


def test_a_reconciliation_adds_exactly_one_immutable_row_and_changes_no_other_table(engine, stuck):
    job, m = stuck
    before_job = job_row(engine, job)
    before = audit_tables(engine)
    out = reconcile.record(engine, job, "killed by a deployment; rows verified against the stored payloads", "reviewer-test")
    after = audit_tables(engine)
    changed = {t for t in before if before[t]["rows"] != after[t]["rows"] or before[t].get("content_hash") != after[t].get("content_hash")}
    assert changed == {"job_reconciliations"}, changed  # every other table: same rows, same content hash
    assert before["job_reconciliations"]["rows"] == 0 and after["job_reconciliations"]["rows"] == 1
    assert job_row(engine, job) == before_job and before_job[2] == "RUNNING"  # the job row is exactly as it was
    with engine.connect() as c:
        row = c.execute(text("SELECT * FROM job_reconciliations")).mappings().one()
    assert row["job_run_id"] == job and row["outcome"] == "DATA_COMPLETE" == out["outcome"]
    assert row["reason"].startswith("killed by a deployment") and row["executed_by"] == "reviewer-test"
    assert row["method"] == reconcile.METHOD and row["method_version"] == reconcile.METHOD_VERSION
    assert row["verified_at"] is not None and row["reconciled_at"] is not None
    ev = row["evidence"]
    assert ev["data_date"] == str(m.dates[3]) and ev["job_run_id"] == job and len(ev["datasets"]) == 8 and ev["written_scope"]["rows_by_table"]
    # the hash binds the evidence: recomputed from what the database stored
    assert hashlib.sha256(json.dumps(ev, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest() == row["evidence_sha256"] == out["evidence_sha256"]
    keep("before_after_table_audit.json", {"before": slim(before), "after": slim(after), "tables_changed": sorted(changed),
                                           "compare": compare(before, after)})
    keep("reconciliation_row.json", {k: row[k] for k in ("id", "job_run_id", "outcome", "reason", "method_version", "verified_at",
                                                         "evidence_sha256", "executed_by", "reconciled_at")} | {"evidence_keys": sorted(ev)})


def test_recording_issues_only_selects_and_a_single_insert_into_job_reconciliations(engine, stuck):
    job, _ = stuck
    seen: list[str] = []

    def spy(conn, cursor, statement, parameters, context, executemany):
        seen.append(re.sub(r"\s+", " ", statement).strip()[:140])
    event.listen(engine, "before_cursor_execute", spy)
    try:
        reconcile.record(engine, job, "checked", "reviewer-test")
    finally:
        event.remove(engine, "before_cursor_execute", spy)
    kinds = {}
    for s in seen:
        kinds[s.split()[0].upper()] = kinds.get(s.split()[0].upper(), 0) + 1
    keep("sql_issued_by_record.json", {"statement_kinds": kinds, "statements": seen})
    assert not [s for s in seen if re.match(r"(UPDATE|DELETE|TRUNCATE|ALTER|DROP|CREATE|GRANT|REVOKE)\b", s, re.I)]
    inserts = [s for s in seen if s.upper().startswith("INSERT")]
    assert len(inserts) == 1 and inserts[0].upper().startswith("INSERT INTO JOB_RECONCILIATIONS")
    assert all(s.upper().startswith(("SELECT", "SET TRANSACTION READ ONLY", "BEGIN", "INSERT INTO JOB_RECONCILIATIONS", "SHOW", "ROLLBACK", "COMMIT")) for s in seen), seen


def test_the_module_cannot_even_express_an_update_or_a_delete_and_nothing_else_imports_it():
    src = open(os.path.join(BACKEND, "aqt", "data", "reconcile.py"), encoding="utf-8").read()
    literals = [n.value for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    sql = " ".join(l for l in literals if re.search(r"\b(SELECT|INSERT|UPDATE|DELETE|TRUNCATE)\b", l, re.I))
    assert not re.search(r"\b(UPDATE|DELETE|TRUNCATE|ALTER|DROP)\b", sql, re.I), "reconcile.py contains a statement that changes or removes data"
    assert len(re.findall(r"\bINSERT INTO\b", sql, re.I)) == 1
    importers = []
    for root, _, files in os.walk(os.path.join(BACKEND, "aqt")):
        for f in files:
            if f.endswith(".py"):
                path = os.path.join(root, f)
                for n in ast.walk(ast.parse(open(path, encoding="utf-8").read())):
                    mods = [n.module] if isinstance(n, ast.ImportFrom) and n.module else [a.name for a in n.names] if isinstance(n, ast.Import) else []
                    if any(m == "aqt.data.reconcile" or (m == "aqt.data" and any(a.name == "reconcile" for a in getattr(n, "names", []))) for m in mods):
                        importers.append(os.path.relpath(path, BACKEND).replace(os.sep, "/"))
    keep("who_imports_the_reconciliation_module.json", {"importers": sorted(set(importers))})
    assert set(importers) == {"aqt/cli.py"}, importers  # not the scheduler, not the API, not the pipeline


# ------------------------------------------------------------------ the database refuses to change what was recorded
def test_the_database_rejects_update_delete_and_truncate_of_the_audit_rows_and_shows_what_it_does_not_protect(engine, stuck):
    job, _ = stuck
    reconcile.record(engine, job, "checked", "reviewer-test")
    with engine.connect() as c:
        triggers = [dict(r) for r in c.execute(text(
            "SELECT c.relname AS table_name, t.tgname AS trigger_name, p.proname AS function_name, "
            "CASE WHEN (t.tgtype & 1) = 1 THEN 'ROW' ELSE 'STATEMENT' END AS level, "
            "(t.tgtype & 4) <> 0 AS on_insert, (t.tgtype & 8) <> 0 AS on_delete, (t.tgtype & 16) <> 0 AS on_update, "
            "(t.tgtype & 32) <> 0 AS on_truncate FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
            "JOIN pg_proc p ON p.oid = t.tgfoid WHERE NOT t.tgisinternal ORDER BY 1, 2")).mappings()]
    protected = {t["table_name"] for t in triggers}
    attempts = []
    for table, stmts in (("job_reconciliations", ("UPDATE job_reconciliations SET outcome='DATA_INCOMPLETE'", "UPDATE job_reconciliations SET reason='x'",
                                                  "DELETE FROM job_reconciliations", "TRUNCATE job_reconciliations")),
                         ("raw_payloads", ("UPDATE raw_payloads SET content_gz='\\x01'", "DELETE FROM raw_payloads", "TRUNCATE raw_payloads"))):
        assert table in protected
        for stmt in stmts:
            with pytest.raises(DBAPIError) as e:
                with engine.begin() as c:
                    c.execute(text(stmt))
            attempts.append({"table": table, "statement": stmt, "rejected": True, "message": str(e.value.orig).splitlines()[0]})
    assert count(engine, "job_reconciliations") == 1 and count(engine, "raw_payloads") > 0
    # job_runs: no trigger. The guarantee that a reconciliation never edits it rests on the code and the statement log above, not on the database.
    unprotected = "job_runs" not in protected
    with engine.connect() as c:
        tx = c.begin()
        c.execute(text("UPDATE job_runs SET error = 'probe' WHERE id = :i"), {"i": job})
        would_change = c.execute(text("SELECT error FROM job_runs WHERE id=:i"), {"i": job}).scalar() == "probe"
        tx.rollback()
    keep("trigger_inventory.json", {"triggers": triggers, "tables_with_triggers": sorted(protected)})
    keep("rejected_modification_attempts.json", {"attempts": attempts, "job_runs_has_no_trigger": unprotected,
                                                 "an_update_of_job_runs_would_be_accepted_by_the_database": would_change})
    assert all(a["rejected"] for a in attempts)
    for needed in ("job_reconciliations", "raw_payloads", "trade_decisions", "fills", "cash_ledger", "order_events", "reviews", "strategy_stage_changes"):
        assert needed in protected, needed
    assert unprotected and would_change, "job_runs now has a trigger: update this test and the review documents"


# ------------------------------------------------------------------ a job is reconciled once
def test_a_second_record_of_the_same_job_is_refused_and_writes_nothing(engine, stuck):
    job, _ = stuck
    first = reconcile.record(engine, job, "first", "tester-1")
    before = audit_tables(engine)
    for reason, who in (("again", "tester-1"), ("a different operator", "tester-2"), ("much later", "tester-1")):
        with pytest.raises(reconcile.NotReconcilable, match="already reconciled by reconciliation"):
            reconcile.record(engine, job, reason, who)
    assert compare(before, audit_tables(engine))["identical"] and count(engine, "job_reconciliations") == 1
    with engine.connect() as c:
        row = c.execute(text("SELECT id, outcome, executed_by FROM job_reconciliations")).one()
    assert row == (first["id"], "DATA_COMPLETE", "tester-1")


def test_a_second_record_cannot_contradict_the_first_even_when_the_data_changed_in_between(engine, stuck, tmp_path):
    job, m = stuck
    reconcile.record(engine, job, "first", "tester")
    with engine.begin() as c:
        c.execute(text("DELETE FROM margin_trades WHERE trade_date=:d"), {"d": m.dates[3]})  # the data is damaged afterwards
    assert reconcile.verify_daily_job(engine, job)["outcome"] == "DATA_INCOMPLETE"  # a read-only check can say so, repeatedly
    with pytest.raises(reconcile.NotReconcilable, match="already reconciled"):
        reconcile.record(engine, job, "second", "tester")  # but no contradicting row is written
    with engine.connect() as c:
        assert c.execute(text("SELECT array_agg(outcome) FROM job_reconciliations")).scalar() == ["DATA_COMPLETE"]
    rep = run_integrity_check(engine, m.dates[0], m.dates[4], str(tmp_path), sha_sample=5)
    assert rep["verdict"]["technical_backtest_ready"] is False  # the damage is caught by the coverage check instead


def test_two_records_of_one_job_at_the_same_moment_produce_one_row(engine, stuck):
    job, _ = stuck
    results, barrier = [], threading.Barrier(2)

    def go(who):
        barrier.wait()
        try:
            results.append(("ok", reconcile.record(engine, job, "concurrent", who)["id"]))
        except reconcile.NotReconcilable as e:
            results.append(("refused", str(e)[:60]))
        except DBAPIError as e:  # the unique key is only a backstop; the advisory lock should make this unnecessary
            results.append(("dberror", str(e.orig)[:60]))
    threads = [threading.Thread(target=go, args=(f"t{i}",)) for i in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    keep("concurrent_record_outcome.json", {"results": results})
    assert sorted(r[0] for r in results) == ["ok", "refused"], results
    assert count(engine, "job_reconciliations") == 1


def test_the_command_line_refuses_a_second_record_and_the_read_only_path_writes_nothing(engine, stuck, monkeypatch, capsys, tmp_path):
    job, _ = stuck
    before = audit_tables(engine)
    cli.main(["reconcile-job", "--job-id", str(job), "--out", str(tmp_path / "ev.json")])  # read-only, repeatable
    cli.main(["reconcile-job", "--job-id", str(job)])
    assert compare(before, audit_tables(engine))["identical"]  # nothing written by the read path (no row, no content change)
    capsys.readouterr()
    cli.main(["reconcile-job", "--job-id", str(job), "--record", "--reason", "first", "--by", "reviewer-test"])
    assert json.loads(capsys.readouterr().out)["outcome"] == "DATA_COMPLETE" and count(engine, "job_reconciliations") == 1
    mid = audit_tables(engine)
    for argv in (["reconcile-job", "--job-id", str(job), "--record", "--reason", "again", "--by", "reviewer-test"],
                 ["reconcile-job", "--job-id", str(job), "--record", "--reason", "again", "--by", "someone-else"]):
        with pytest.raises(SystemExit) as e:
            cli.main(argv)
        assert "reconcile-job refused" in str(e.value) and "already reconciled" in str(e.value)
    assert compare(mid, audit_tables(engine))["identical"] and count(engine, "job_reconciliations") == 1
    with pytest.raises(SystemExit, match="reconcile-job refused"):  # a job that is not stuck is refused the same way, on either path
        with engine.connect() as c:
            done = c.execute(text("SELECT id FROM job_runs WHERE status='SUCCESS' LIMIT 1")).scalar()
        cli.main(["reconcile-job", "--job-id", str(done), "--record", "--reason", "x", "--by", "y"])
    with pytest.raises(SystemExit, match="reconcile-job refused"):
        cli.main(["reconcile-job", "--job-id", str(done)])


def test_the_interim_ledger_file_can_repeat_but_never_makes_a_date_usable(engine, stuck, tmp_path, capsys):
    job, m = stuck
    p = str(tmp_path / "ledger.jsonl")
    for _ in range(2):  # an interim file entry is evidence for reviewers; repeating it is allowed and traceable (its own hash chain)
        cli.main(["reconcile-job", "--job-id", str(job), "--ledger", p, "--reason", "interim", "--by", "reviewer-test"])
    capsys.readouterr()
    assert reconcile.ledger_verify(p)["ok"] and reconcile.ledger_verify(p)["entries"] == 2
    assert count(engine, "job_reconciliations") == 0
    rep = run_integrity_check(engine, m.dates[0], m.dates[4], str(tmp_path), sha_sample=5)
    assert rep["reconciled_days"] == [] and rep["verdict"]["technical_backtest_ready"] is False


# ------------------------------------------------------------------ the readiness truth table
def _kill_a_second_run(engine, fetcher, monkeypatch, d):
    with monkeypatch.context() as mp:
        mp.setattr(pipeline, "compute_for_dates", lambda *a, **k: (_ for _ in ()).throw(Killed()))
        with pytest.raises(Killed):
            pipeline.run_daily_update(engine, d, fetcher)
    with engine.connect() as c:
        return c.execute(text("SELECT max(id) FROM job_runs WHERE status='RUNNING' AND params->>'date'=:d"), {"d": str(d)}).scalar()


def _publish(engine, m, tmp_path):
    """Exactly what the daily integrity check publishes, for a short synthetic window (revenue and unknown weekdays are not the point here)."""
    rep = run_integrity_check(engine, m.dates[0], m.dates[4], str(tmp_path), sha_sample=5)
    rep.update(revenue_months=[], unknown_weekdays=[])
    v = _verdict(rep)
    set_state(engine, "data_readiness", {
        "technical_backtest_ready": v["technical_backtest_ready"], "coverage_complete": v["coverage"]["complete"],
        "technical_ready_through": v["technical_ready_through"], "window": rep["window"],
        "quality_status": v["quality"]["status"], "fundamental_backtest_ready": False})
    return v


def _usable(engine, end):
    with session_scope(engine) as s:
        try:
            check_readiness(s, False, end)
            return True
        except DataNotReady:
            return False


def _world(engine, fetcher, m, monkeypatch, stuck_days=()):
    monkeypatch.setattr(reconcile, "STALE_AFTER", timedelta(0))
    for d in m.dates[:5]:
        pipeline.run_daily_update(engine, d, fetcher)
    return {d: _kill_a_second_run(engine, fetcher, monkeypatch, d) for d in stuck_days}


def _flag(engine, m, day, classification=None):
    with session_scope(engine) as s:
        sid = s.scalar(text("SELECT min(security_id) FROM daily_prices WHERE trade_date=:d AND close IS NOT NULL").bindparams(d=day))
        at = datetime.combine(day, datetime.min.time()).astimezone() + timedelta(hours=20)
        s.add(DataQualityIssue(check_name="post_hoc", severity="ERROR", dataset="daily_prices", security_id=sid, trade_date=day, detail={},
                               classification=classification, blocks_backtest=False, known_at=at, effective_at=at))


def _scenarios():
    # name -> (what it is, expected technical_backtest_ready, expected technical_ready_through index into dates (None = no date), ends that must be usable, ends that must not)
    return {
        "A_no_stuck_job": ("every day finished SUCCESS", True, 4, [0, 2, 3, 4], ["after_window"]),
        "B_deployment_killed_job_data_complete_not_reconciled": ("job left RUNNING, data is in fact complete, nobody reconciled yet", False, 2, [0, 2], [3, 4]),
        "C_reconciled_data_complete": ("the same job, then a DATA_COMPLETE reconciliation", True, 4, [0, 2, 3, 4], ["after_window"]),
        "D_stuck_and_data_missing_not_reconciled": ("job RUNNING and one dataset of that day is missing", False, None, [], [0, 2, 3, 4]),
        "E_reconciled_but_incomplete": ("job RUNNING, dataset missing, reconciliation says DATA_INCOMPLETE", False, None, [], [0, 2, 3, 4]),
        "F_reconciled_complete_then_data_lost": ("DATA_COMPLETE recorded, then a dataset of that day disappears", False, None, [], [0, 2, 3, 4]),
        "G_reconciled_complete_then_unclassified_quality_failure": ("DATA_COMPLETE recorded, then an unclassified ERROR flag on that day", False, None, [], [0, 2, 3, 4]),
        "H_reconciled_then_a_new_job_is_stuck_on_the_same_day": ("DATA_COMPLETE recorded, then another run of that day is killed", False, 2, [0, 2], [3, 4]),
        "I_two_stuck_jobs_only_the_later_day_reconciled": ("stuck on day 2 and day 3; only day 3 reconciled", False, 1, [0], [2, 3, 4]),
    }


@pytest.mark.parametrize("name", sorted(_scenarios()))
def test_readiness_truth_table(engine, fetcher, synthetic_market, monkeypatch, tmp_path, name):
    m = synthetic_market
    what, want_ready, want_through, usable_ends, blocked_ends = _scenarios()[name]
    d = m.dates
    stuck_days = {"I_two_stuck_jobs_only_the_later_day_reconciled": (d[2], d[3])}.get(name, () if name.startswith("A_") else (d[3],))
    jobs = _world(engine, fetcher, m, monkeypatch, stuck_days)
    if name in ("D_stuck_and_data_missing_not_reconciled", "E_reconciled_but_incomplete"):
        with engine.begin() as c:
            c.execute(text("DELETE FROM margin_trades WHERE trade_date=:d"), {"d": d[3]})
    if name == "E_reconciled_but_incomplete":
        assert reconcile.record(engine, jobs[d[3]], "checked", "tester")["outcome"] == "DATA_INCOMPLETE"
    if name in ("C_reconciled_data_complete", "F_reconciled_complete_then_data_lost", "G_reconciled_complete_then_unclassified_quality_failure",
                "H_reconciled_then_a_new_job_is_stuck_on_the_same_day"):
        assert reconcile.record(engine, jobs[d[3]], "checked", "tester")["outcome"] == "DATA_COMPLETE"
    if name == "I_two_stuck_jobs_only_the_later_day_reconciled":
        assert reconcile.record(engine, jobs[d[3]], "checked", "tester")["outcome"] == "DATA_COMPLETE"
    if name == "F_reconciled_complete_then_data_lost":
        with engine.begin() as c:
            c.execute(text("DELETE FROM institutional_trades WHERE trade_date=:d"), {"d": d[3]})
    if name == "G_reconciled_complete_then_unclassified_quality_failure":
        _flag(engine, m, d[3])
    if name == "H_reconciled_then_a_new_job_is_stuck_on_the_same_day":
        _kill_a_second_run(engine, fetcher, monkeypatch, d[3])
    v = _publish(engine, m, tmp_path)
    after_window = d[4] + timedelta(days=1)
    end_of = lambda x: after_window if x == "after_window" else d[x]  # noqa: E731
    row = {"scenario": name, "state": what, "technical_backtest_ready": v["technical_backtest_ready"],
           "technical_ready_through": v["technical_ready_through"], "quality_status": v["quality"]["status"],
           "usable_end_dates": {str(end_of(x)): _usable(engine, end_of(x)) for x in sorted(set(usable_ends) | set(blocked_ends), key=str)}}
    keep(f"truth_table_{name}.json", row)
    assert v["technical_backtest_ready"] is want_ready, row
    assert v["technical_ready_through"] == (None if want_through is None else str(d[want_through])), row
    for x in usable_ends:
        assert _usable(engine, end_of(x)), (x, row)
    for x in blocked_ends:
        assert not _usable(engine, end_of(x)), (x, row)


def test_the_scenario_table_covers_every_case_the_review_asked_for():
    names = " ".join(_scenarios())
    for needed in ("deployment_killed", "data_complete_not_reconciled", "reconciled_data_complete", "reconciled_but_incomplete", "data_missing",
                   "data_lost", "unclassified_quality_failure", "new_job_is_stuck"):
        assert needed in names, needed
