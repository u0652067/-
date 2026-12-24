"""Independent, read-only verifier for the immutable-baseline review package (tamper BEFORE the first snapshot).

It does not import the code under review and does not trust earlier verifier outputs. It recomputes from the zip, from git and (read-only) docker:
  * zip CRC / member hashes / byte-identity of every member with its git blob / MISSING and EXTRA members
  * that all three earlier packages still exist with the recorded SHA-256 (cross index)
  * the job 2065 baseline manifest REGENERATED HERE from the stored 2026-11-05 evidence (JSON + CSV), compared with the committed manifest,
    its canonical SHA-256 vs. the pin written in the code, the source-file hashes, rows_sha256 recomputed from the CSV, the eight datasets
  * the code (AST / source): baseline is checked before the live look and before the INSERT; no baseline -> refusal; job_baseline has no database access
  * the sandbox evidence: eleven tampers made BEFORE the first snapshot are all refused with nothing written; the earlier nine AFTER-snapshot tampers; the
    no-baseline cases; embedded-baseline states; both DB-side proposals (not applied)
  * test outputs (targeted + five-seed matrix, zero skipped), mutation check, isolation, production containers (docker inspect)
Run as a clean process:  python -I -B verify_baseline_package.py ...   It writes only --out.
"""
import argparse
import ast
import csv
import hashlib
import io
import json
import re
import subprocess
import sys
import zipfile

# ---- hardening (2026-11-07): every inability to verify is a readable failure with a non-zero exit code, never a traceback, never a pass ----
class Fatal(Exception):
    """Verification cannot be completed (no member list, bad JSON, unknown tool version, commit missing, ...). Exit code 1."""


_STATE = {"out": None, "lines": None, "fails": None}
KNOWN_TOOL_VERSIONS = ("2026-11-05.2", "2026-11-07.3")


def _die(tp, e, tb):
    fatal = tp is Fatal
    msg = str(e) if fatal else f"internal error ({tp.__name__}: {e}); verification was NOT completed - this is NOT a pass"
    ls = _STATE["lines"] if _STATE["lines"] is not None else []
    ls.append(f"[FAIL] {msg}")
    ls.append("")
    ls.append(f"SUMMARY: VERIFICATION INCOMPLETE - {'cannot continue' if fatal else 'internal error'}: {msg}")
    text = "\n".join(ls) + "\n"
    if _STATE["out"]:
        try:
            open(_STATE["out"], "w", encoding="utf-8", newline="\n").write(text)
        except OSError:
            pass
    sys.stdout.buffer.write(text.encode("utf-8", "replace"))
    sys.stdout.flush()
    sys.exit(1 if fatal else 2)


sys.excepthook = _die


def _read(path):
    try:
        return open(path, "rb").read()
    except OSError as e:
        raise Fatal(f"cannot read {path}: {e}")


def _open_zip(b):
    import zipfile as _z
    try:
        return _z.ZipFile(io.BytesIO(b))
    except _z.BadZipFile as e:
        raise Fatal(f"the package is not a readable zip file: {e}")


def _jl(b, what="JSON"):
    try:
        return json.loads(b)
    except (ValueError, TypeError) as e:
        raise Fatal(f"{what} is not valid JSON ({e}); the package or its evidence is corrupt")


def _need_list(data):
    if "SHA256SUMS.txt" not in data:
        raise Fatal("the package has no SHA256SUMS.txt member list: it cannot be verified (a CRC check alone is not verification)")


def _known_version(v, where):
    if v not in KNOWN_TOOL_VERSIONS:
        raise Fatal(f"{where}: unknown tool version {v!r} (known: {', '.join(KNOWN_TOOL_VERSIONS)})")


def _stop_if_missing(missing):
    if missing:
        raise Fatal(f"{len(missing)} member(s) the package must contain are absent ({', '.join(map(str, missing[:5]))}...); the remaining checks need them")


p = argparse.ArgumentParser()
p.add_argument("--zip", required=True)
p.add_argument("--repo", required=True)
p.add_argument("--integ-commit", required=True)
p.add_argument("--review-commit", required=True)
p.add_argument("--integ", required=True)
p.add_argument("--prod-before", required=True)
p.add_argument("--out", required=True)
p.add_argument("--git", default="git")
p.add_argument("--expect-integ", type=int, required=True)
p.add_argument("--expect-targeted", type=int, required=True)
a = p.parse_args()
_STATE["out"] = a.out

lines, fails = [], []
_STATE["lines"] = lines
_STATE["fails"] = fails
R = "evidence/2026-11-07_job_baseline_review/"
J = "evidence/2026-11-05_job_2065_reconciliation/"
PREV_INTEG = "cf9aa656ab2098ae1adcbd77bbc29a5e14e2ab8c"
OLD_ZIPS = {"data/reports/PIT_institutional_review.zip": "87d152182a0b435771ec6d99d169f6139d0698e3c6dfe09fc249f3262ee77844",
            "data/reports/RECONCILIATION_review.zip": "21a99990fb1975b044b5964941ef1d2a0952e22c8c0b4f4d6a4a6239e7d41c8d",
            "data/reports/RECONCILIATION_SNAPSHOT_review.zip": "41f6497565b3ecc527a0a390e7f6e8968d3071a40333ca8aca21efe7ee8aeb33"}


def say(s=""):
    lines.append(s)


def check(name, ok, detail=""):
    say(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  -- {detail}" if detail else ""))
    if not ok:
        fails.append(name)
    return ok


def git(*args, cwd=None):
    r = subprocess.run([a.git, "--no-optional-locks", *args], cwd=cwd or a.repo, capture_output=True)
    if r.returncode != 0:
        raise Fatal(f"git {' '.join(args)}: {r.stderr.decode('utf-8', 'replace')[:200]}")
    return r.stdout


def blob(commit, path):
    return git("show", f"{commit}:{path}")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def utc(s):  # '2026-11-02 22:15:00.198818+08:00' -> '2026-11-02T14:15:00.198818Z' (re-implemented, no import of the code under review)
    from datetime import datetime, timezone
    d = datetime.fromisoformat(s)
    assert d.tzinfo is not None
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


zb = _read(a.zip)
say("Immutable-baseline review package verifier (independent, read-only)")
say(f"zip SHA-256 : {sha(zb)}   size {len(zb)}")
say(f"integration : {git('rev-parse', a.integ_commit).decode().strip()}   review branch: {git('rev-parse', a.review_commit).decode().strip()}")
say(f"python      : {sys.version.split()[0]} isolated={sys.flags.isolated}")
say("")
zf = _open_zip(zb)
check("zip CRC", zf.testzip() is None)
names = [n for n in zf.namelist() if not n.endswith("/")]
check("no duplicate member names", len(names) == len(set(names)), f"{len(names)} members")
data = {n: zf.read(n) for n in names}
_need_list(data)
sums = dict(reversed(l.split("  ", 1)) for l in data["SHA256SUMS.txt"].decode().splitlines() if l)
bad = [n for n in names if n != "SHA256SUMS.txt" and sums.get(n) != sha(data[n])]
check("SHA256SUMS.txt equals the recomputed hash of every member", not bad and set(sums) == set(names) - {"SHA256SUMS.txt"}, str(bad[:4]))

CODE = ["backend/aqt/data/job_baseline.py", "backend/aqt/data/job_snapshot.py", "backend/aqt/data/reconcile.py", "backend/aqt/data/integrity.py", "backend/aqt/cli.py",
        "backend/tests/baselines.py", "backend/tests/test_job_baseline.py", "backend/tests/test_job_snapshot.py", "backend/tests/test_job_runs_lock_proposal.py",
        "backend/tests/test_reconciliation.py", "backend/tests/test_reconciliation_review.py", "backend/tests/test_integration_cli_entries.py",
        "backend/ops/make_job_2065_baseline.py", "backend/ops/proposed_job_runs_lock.sql", "backend/ops/proposed_job_run_events.sql",
        "evidence/JOB_RUNS_DB_PROTECTION_PROPOSAL.md", "evidence/MIGRATION_PLAN_0004_0005.md", "TASKS.md", "CHANGELOG.md"]
JOB_FILES = ["JOB_2065_INCIDENT.md", "verify_job_2065_production_readonly.json", "job_2065_row_by_row.csv", "raw_disk_mirror_sha256.txt",
             "reconciliation_ledger.jsonl", "sandbox_reconcile.sh", "sandbox_reconcile_log.txt", "scheduler_log_excerpt.txt", "PR9_REVIEW_NOTES.md",
             "job_2065_baseline_manifest.json"]
claims = {f"code/{c}": (a.integ_commit, c) for c in CODE}
claims |= {f"job_2065/original/{f}": (a.integ_commit, J + f) for f in JOB_FILES}
MAP = {"BASELINE_REVIEW.md": "BASELINE_REVIEW.md", "REVIEW_STATUS.md": "REVIEW_STATUS.md", "PRE_SNAPSHOT_TAMPER_RESULTS.md": "PRE_SNAPSHOT_TAMPER_RESULTS.md",
       "code/diff_previous_to_baseline.patch": "diff_previous_to_baseline.patch", "verifier/verify_baseline_package.py": "verifier/verify_baseline_package.py",
       "sandbox/mutation_check.txt": "mutation_check.txt"}
claims |= {k: (a.review_commit, R + v) for k, v in MAP.items()}
for f in [x for x in git("ls-tree", "-r", "--name-only", a.review_commit, R).decode().split("\n") if x]:
    rel = f[len(R):]
    if rel.startswith("sandbox_evidence/"):
        claims["sandbox/" + rel[len("sandbox_evidence/"):]] = (a.review_commit, f)
    elif rel == "sandbox_test_output.txt":
        claims["sandbox/sandbox_test_output.txt"] = (a.review_commit, f)
    elif rel.startswith(("matrix/", "isolation/")):
        claims[rel] = (a.review_commit, f)
claims["isolation/INCIDENT_SHARED_TESTDB_DEADLOCK.md"] = (a.review_commit, "evidence/2026-11-05_institutional_pit/isolation/INCIDENT_SHARED_TESTDB_DEADLOCK.md")
missing = sorted(k for k in claims if k not in data)
extra = sorted(n for n in names if n not in claims and n != "SHA256SUMS.txt")
check("no MISSING members (claimed, absent)", not missing, str(missing[:6]))
check("no EXTRA members (present, claimed by nothing)", not extra, str(extra[:6]))
_stop_if_missing(missing)
differ = [k for k, (c, path) in sorted(claims.items()) if k in data and blob(c, path) != data[k]]
check(f"{len(claims) - len(differ)} members are byte-identical to their git blob", not differ, f"differ={differ[:6]}")

# ---------------------------------------------------------------- cross index
say("")
say("== earlier packages and evidence are kept (cross index)")
for path, want in OLD_ZIPS.items():
    try:
        got = sha(open(f"{a.repo}/{path}", "rb").read())
    except OSError as e:
        got = str(e)
    check(f"{path} exists with SHA-256 {want[:16]}...", got == want, got[:16])
check("the 61-member reconciliation package still has 61 members and the snapshot package 77",
      len(zipfile.ZipFile(f"{a.repo}/data/reports/RECONCILIATION_review.zip").namelist()) == 61 and len(zipfile.ZipFile(f"{a.repo}/data/reports/RECONCILIATION_SNAPSHOT_review.zip").namelist()) == 77)
tree = set(git("ls-tree", "-r", "--name-only", a.review_commit).decode().split("\n"))
for must in ("evidence/2026-11-07_reconciliation_review/verifier_output/verifier_output.txt", "evidence/2026-11-07_job_snapshot_review/verifier_output/verifier_output.txt",
             "evidence/2026-11-05_institutional_pit/isolation/INCIDENT_SHARED_TESTDB_DEADLOCK.md"):
    check(f"{must} is still in the review branch", must in tree)
review_md = data["BASELINE_REVIEW.md"].decode()
check("the review document lists all three earlier packages with their SHA-256", all(s in review_md for s in OLD_ZIPS.values()))
check("the earlier failed / interrupted matrix and deadlock evidence is still in the review branch",
      any("INTERRUPTED" in git("show", f"{a.review_commit}:{t}").decode("utf-8", "replace") for t in tree if re.search(r"seed_matrix_.*\.txt$", t)))

# ---------------------------------------------------------------- baseline manifest: regenerated here
say("")
say("== job 2065 baseline manifest, regenerated independently from the stored 2026-11-05 evidence")
orig = {f: data[f"job_2065/original/{f}"] for f in JOB_FILES}
ev = _jl(orig["verify_job_2065_production_readonly.json"], "the stored job 2065 evidence")
_known_version(ev["method_version"], "the stored job 2065 evidence")
rows = [{"dataset": r["dataset"], "code": r["code"], "raw_payload_id": int(r["raw_payload_id"]),
         "stored_raw_payload_id": int(r["stored_raw_payload_id"]) if r["stored_raw_payload_id"] else None, "fields": int(r["fields"]),
         "payload_sha256": r["payload_sha256"] or None, "stored_sha256": r["stored_sha256"] or None, "match": r["match"] == "True"}
        for r in csv.DictReader(io.StringIO(orig["job_2065_row_by_row.csv"].decode("utf-8")))]
check("rows_sha256 of the stored evidence is recomputed from the row-by-row CSV (8,838 rows, all matching)",
      sha(json.dumps(rows, sort_keys=True).encode()) == ev["rows_sha256"] and len(rows) == 8838 == ev["rows_compared"] == ev["rows_matching"] and all(r["match"] for r in rows))
mine = [j for j in ev["same_day_jobs"] if j["id"] == 2065]
mine_ok = len(mine) == 1 and mine[0]["finished_at"] == "None" and mine[0]["status"] == "RUNNING"
check("same_day_jobs shows 2065 as the one unfinished RUNNING run (the basis of the derived job_name / end_state)", mine_ok)
mine_expected = {
    "schema": "aqt.job_baseline_manifest/1",
    "job": {"job_run_id": 2065, "job_name": "daily_update", "status": "RUNNING", "started_at": utc(ev["started_at"]), "end_state": "UNFINISHED",
            "data_date": ev["data_date"], "params": {"date": ev["data_date"]}, "result": ev["job_result_in_job_runs"]},
    "datasets": sorted(({"dataset": d["dataset"], "source": d["source"], "url": d["url"], "raw_payload_id": d["raw_payload_id"], "payload_sha256": d["sha256"],
                         "payload_gz_bytes": d["gz_bytes"], "fetched_at": utc(d["fetched_at"]), "http_status": d["http_status"], "parse_status": d["parse_status"],
                         "payload_records": d["payload_records"], "stored_rows": d["stored_rows"], "stored_rows_from_this_payload": d["stored_rows_from_this_payload"],
                         "value_mismatches": d["value_mismatches"], "ok": d["ok"]} for d in ev["datasets"]), key=lambda x: x["dataset"]),
    "totals": {"rows_compared": ev["rows_compared"], "rows_matching": ev["rows_matching"], "rows_sha256": ev["rows_sha256"]},
    "written_scope": {"payload_ids": sorted(ev["written_scope"]["payload_ids"]), "rows_by_table": dict(sorted(ev["written_scope"]["rows_by_table"].items()))},
    "sources": sorted(({"file": n, "sha256": sha(orig[n])} for n in ("verify_job_2065_production_readonly.json", "job_2065_row_by_row.csv",
                                                                      "raw_disk_mirror_sha256.txt", "JOB_2065_INCIDENT.md")), key=lambda s: s["file"]),
    "capture": {"captured_at": utc(ev["verified_at"].replace("+00:00", "+00:00")), "tool": "python -m aqt.cli reconcile-job --job-id 2065 (read-only transaction)",
                "tool_method_version": ev["method_version"], "environment": "production database, read-only, 2026-11-05"},
}
committed = _jl(orig["job_2065_baseline_manifest.json"], "the committed baseline manifest")
_known_version(committed.get("capture", {}).get("tool_method_version"), "the committed baseline manifest (capture.tool_method_version)")
derivations = committed.pop("derivations")
check("the committed manifest equals the one regenerated here (every field except the stated derivations)", canon(committed) == canon(mine_expected))
check("the committed file is exactly the canonical manifest plus one newline, and its canonical SHA-256 is the pin",
      orig["job_2065_baseline_manifest.json"].decode() == canon(committed | {"derivations": derivations}) + "\n")
pin = sha(canon(committed | {"derivations": derivations}).encode())
code_pin = re.search(r"PINNED_BASELINES = \{2065: \"([0-9a-f]{64})\"\}", data["code/backend/aqt/data/job_baseline.py"].decode())
check("the SHA-256 pinned in the code equals the recomputed canonical manifest SHA-256", bool(code_pin) and code_pin.group(1) == pin, pin)
check("the derived fields (job_name, params, end_state) are declared in the manifest, nothing else is derived", set(derivations) == {"job_name", "params", "end_state"})
check("no null anywhere in the manifest; all times are canonical UTC with microseconds; eight distinct datasets",
      "null" not in canon(committed) and all(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z", d["fetched_at"]) for d in committed["datasets"])
      and len({d["dataset"] for d in committed["datasets"]}) == 8 and len({d["raw_payload_id"] for d in committed["datasets"]}) == 8)
mc = _jl(data["sandbox/job_2065_baseline_manifest_check.json"])
check("the sandbox run recorded the same manifest SHA-256 and the same pin", mc["manifest_sha256"] == pin == mc["pinned_in_code"])

# ---------------------------------------------------------------- the code
say("")
say("== code of the integration commit")
rc = data["code/backend/aqt/data/reconcile.py"].decode()
rec = ast.unparse(next(n for n in ast.walk(ast.parse(rc)) if isinstance(n, ast.FunctionDef) and n.name == "record"))
check("record(): prior check -> baseline validation -> live verification -> comparison -> INSERT, in that order",
      rec.index("_prior(") < rec.index("job_baseline.validate") < rec.index("verify_daily_job(engine") < rec.index("job_baseline.compare") < rec.index("INSERT INTO"))
check("record(): no baseline or no pin is a refusal (NotReconcilable) and any difference is a refusal before the write",
      "no immutable baseline" in rec and "is not what the immutable baseline says; nothing was written" in rec and rec.index("diffs:") < rec.index("INSERT INTO"))
check("record(): the baseline is embedded in the evidence that the evidence hash covers", "evidence['baseline'] = job_baseline.embed" in rec)
check("reconcile.py still has exactly one INSERT and no UPDATE / DELETE / TRUNCATE in any SQL string",
      rc.count("INSERT INTO job_reconciliations") == 1 and not re.search(r"\"[^\"\n]*\b(UPDATE|DELETE FROM|TRUNCATE|ALTER|DROP)\b[^\"\n]*\"", rc.replace("job_runs is history", "")))
jb_src = data["code/backend/aqt/data/job_baseline.py"].decode()
jb_tree = ast.parse(jb_src)
mods = [n.module if isinstance(n, ast.ImportFrom) else x.name for n in ast.walk(jb_tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for x in (n.names if isinstance(n, ast.Import) else [n])]
calls = {n.func.attr for n in ast.walk(jb_tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
check("job_baseline.py has no database access of its own (no sqlalchemy / aqt.db import, no .execute)", not [m for m in mods if m and m.startswith(("sqlalchemy", "aqt.db"))] and "execute" not in calls)
check("job_baseline.py: a pin is mandatory, unknown schema / tool version / non-UTC time / null / missing dataset are refusals",
      "no pinned SHA-256" in jb_src and "unknown baseline schema" in jb_src and "unknown tool version" in jb_src and "canonical UTC" in jb_src and "a null never enters" in jb_src
      and "exactly the eight datasets" in jb_src)
check("the integrity side can say NO_BASELINE, BASELINE_INVALID, BASELINE_NOT_PINNED, BASELINE_MISMATCH (and the snapshot check calls it before trusting a match)",
      all(s in jb_src for s in ("NO_BASELINE", "BASELINE_INVALID", "BASELINE_NOT_PINNED", "BASELINE_MISMATCH")) and "job_baseline.check_embedded" in data["code/backend/aqt/data/job_snapshot.py"].decode())
cli = data["code/backend/aqt/cli.py"].decode()
check("the command line takes --baseline and --baseline-sha256, loads the file with the pin, and turns every failure into a 'reconcile-job refused' exit",
      "--baseline-sha256" in cli and "job_baseline.load(fh.read(), pin)" in cli and "job_baseline.BaselineError, OSError" in cli)
importers = {}
for path in [f for f in git("ls-tree", "-r", "--name-only", a.integ_commit, "backend/aqt").decode().split("\n") if f.endswith(".py")]:
    for node in ast.walk(ast.parse(blob(a.integ_commit, path).decode("utf-8"))):
        ms = [node.module] if isinstance(node, ast.ImportFrom) and node.module else [x.name for x in node.names] if isinstance(node, ast.Import) else []
        for target in ("reconcile", "job_baseline"):
            if any(m == f"aqt.data.{target}" for m in ms) or (isinstance(node, ast.ImportFrom) and node.module == "aqt.data" and any(x.name == target for x in node.names)):
                importers.setdefault(target, set()).add(path)
check("only aqt/cli.py imports the reconciliation module; only cli, reconcile and job_snapshot import the baseline module",
      importers.get("reconcile") == {"backend/aqt/cli.py"} and importers.get("job_baseline") == {"backend/aqt/cli.py", "backend/aqt/data/reconcile.py", "backend/aqt/data/job_snapshot.py"}, str(importers))
diff = git("diff", PREV_INTEG, a.integ_commit, "--", *CODE[:5])
check("the diff against the previous integration commit equals one regenerated from git", diff.replace(b"\r\n", b"\n") == data["code/diff_previous_to_baseline.patch"])
check("the previous integration commit is an ancestor (history was not rewritten)", subprocess.run([a.git, "merge-base", "--is-ancestor", PREV_INTEG, a.integ_commit], cwd=a.repo).returncode == 0)

# ---------------------------------------------------------------- sandbox evidence
say("")
say("== sandbox evidence (expectations written here)")
S = lambda n: _jl(data["sandbox/" + n])  # noqa: E731
PRE = ["status_changed", "start_time_by_one_microsecond", "data_date_moved", "params_extended", "result_written", "job_name_changed", "error_text_added",
       "scope_a_stored_value_changed", "scope_a_dataset_lost_its_rows", "scope_valuation_rows_lost", "scope_a_quote_row_lost"]
got_pre = sorted(re.match(r"sandbox/sandbox_pre_snapshot_tamper_(.+)\.json$", n).group(1) for n in data if re.match(r"sandbox/sandbox_pre_snapshot_tamper_.+\.json$", n))
check("eleven pre-snapshot tampers are present: status, start time, data date, params, result, job name, error, and four dataset-scope changes", got_pre == sorted(PRE))
only_view = 0
ok_pre = True
for n in PRE:
    t = S(f"sandbox_pre_snapshot_tamper_{n}.json")
    good = (t["record_refused"] is True and t["reconciliation_rows"] == 0 and t["no_table_changed_by_the_attempt"] is True and t["tamper_sql"]
            and ("immutable baseline" in t["message"] or "only a stuck daily_update" in t["message"] or "cannot be snapshotted" in t["message"]))
    if t["first_sight_view"]["verification_ran"]:
        only_view += 1
        good = good and "immutable baseline" in t["message"] and "Differs in:" in t["message"]
    ok_pre &= bool(good)
    say(f"   {n:34s} refused={t['record_refused']} rows={t['reconciliation_rows']} first-sight verification ran={t['first_sight_view']['verification_ran']}")
check("every pre-snapshot tamper: record refused, zero reconciliation rows, no table changed by the attempt; where the live look alone would have produced a snapshot, "
      "the refusal names the differing fields of the baseline", ok_pre)
check("for at least eight of them a verification of the tampered state alone would have produced a snapshot (the gap the snapshot cannot close)", only_view >= 8, str(only_view))
nb = S("sandbox_no_baseline_fail_closed.json")
check("a job without a baseline: record refused; a snapshot-bearing reconciliation without baseline is NO_BASELINE; readiness false; read-only verification still works",
      nb["record_refused"] == "no immutable baseline" and nb["legacy_snapshot_without_baseline"] == "NO_BASELINE" and nb["technical_backtest_ready"] is False and nb["read_only_verification_still_works"] is True)
es = S("sandbox_embedded_baseline_states.json")
check("edited / swapped / other-job / removed embedded baselines are BASELINE_INVALID / BASELINE_MISMATCH / BASELINE_INVALID / NO_BASELINE; a different baseline for 2065 is BASELINE_NOT_PINNED",
      es == {"edited_manifest": "BASELINE_INVALID", "swapped_consistent_manifest": "BASELINE_MISMATCH", "other_job": "BASELINE_INVALID", "baseline_removed": "NO_BASELINE",
             "job_2065_other_baseline": "BASELINE_NOT_PINNED"})
bi = S("sandbox_baseline_in_evidence.json")
check("an untampered job is recorded with the baseline embedded (IDENTICAL), MATCH, and the evidence carries the manifest SHA-256",
      bi["comparison"] == "IDENTICAL" and bi["audit_state"] == "MATCH" and re.fullmatch(r"[0-9a-f]{64}", bi["manifest_sha256"]) and bi["fields_compared"] > 100)
fc = S("job_2065_baseline_every_field_compared.json")
single = fc["single_changes_and_what_compare_reported"]
need_keys = {"job.status", "job.started_at", "job.data_date", "job.params", "job.result", "job.job_name", "job.finished_at", "totals.rows_sha256", "totals.rows_compared",
             "written_scope.payload_ids", "written_scope.rows_by_table.daily_prices", "written_scope.rows_by_table.brand_new_table"}
check("for the job 2065 baseline each single-field change is reported as a difference (job fields, dataset sha256 / id / time / rows / mismatches / ok, totals, write scope)",
      fc["identical_case"] == [] and need_keys <= set(single) and all(k in v for k, v in single.items()) and len(single) >= 18
      and sum(1 for k in single if k.startswith("datasets.")) >= 6, f"{len(single)} cases")
# the earlier nine after-snapshot tampers still pass the same expectations
EXPECT = {"status_only": (None, 2), "status_and_end_time": ({"status", "end_state", "finished_at"}, 2), "start_time_by_one_microsecond": ({"started_at"}, 2),
          "end_time_added": ({"end_state", "finished_at"}, 2), "scope_params_extended": ({"params"}, 2), "result_written": ({"result"}, 2),
          "data_date_moved_earlier": ({"data_date", "params"}, 1), "job_name": ({"job_name"}, 2), "error_text_added": ({"error_sha256"}, 2)}
ok_post = True
for n, (fields, ix) in EXPECT.items():
    t = S(f"sandbox_tamper_{n}.json")
    dates = sorted(t["end_dates_usable"])
    aud = t["audit"]
    good = (t["database_accepted_the_update"] is True and aud["state"] == "MISMATCH" and aud["usable"] is False and t["technical_backtest_ready"] is False
            and t["technical_ready_through"] == dates[ix] and all(t["end_dates_usable"][d] == (d <= dates[ix]) for d in dates)
            and t["tables_changed_by_the_tamper"] == ["job_runs"] and t["tables_changed_by_integrity_and_readiness"] == ["system_state"]
            and t["statements_issued_by_the_check"]["UPDATE"] == 0 and t["statements_issued_by_the_check"]["DELETE"] == 0 and t["reconciliation_rows_unchanged"])
    good = good and ((aud["differing_fields"] is None) if fields is None else set(aud["differing_fields"]) == fields)
    ok_post &= bool(good)
check("the earlier nine tampers AFTER the snapshot are still detected and fail closed exactly as before (kept and re-run)", ok_post)
un = S("sandbox_unchanged_job_usable.json")
check("control: the unchanged job is MATCH, usable and ready; the check wrote only system_state", un["audit"]["state"] == "MATCH" and un["verdict"]["ready"] is True and un["tables_changed_by_the_check"] == ["system_state"])
p1 = S("proposal_job_runs_lock_in_rolled_back_transaction.json")
p2 = S("proposal_job_run_events_in_rolled_back_transaction.json")
check("DB-side proposal 1 (lock): NOT applied, nothing left behind, real lifecycle allowed, nine other cases refused by the database",
      p1["NOT_APPLIED"] is True and p1["committed_database_afterwards"] == {"job_runs_triggers": [], "aqt_job_runs_functions": [], "job_reconciliations_rows": 0}
      and p1["results"]["real_lifecycle_insert_then_one_update"] == "allowed" and len(p1["results"]) == 9)
chain = p2["results"]["lifecycle_chain_recomputed_outside_the_database"]
check("DB-side proposal 2 (append-only event ledger): NOT applied, no table or trigger left; START/FINISH chain recomputed outside the database; update / delete / truncate of events and edits of a finished job refused",
      p2["NOT_APPLIED"] is True and p2["committed_database_afterwards"] == {"job_run_events_table": None, "job_runs_triggers": 0} and chain == ["START", "FINISH"]
      and all(p2["results"][k] for k in ("update_of_an_event", "delete_of_an_event", "truncate_of_the_ledger", "a_finished_job_cannot_be_edited_after_the_fact")))
for f in ("proposed_job_runs_lock.sql", "proposed_job_run_events.sql"):
    s = data[f"code/backend/ops/{f}"].decode()
    check(f"{f} says PROPOSED / NOT APPLIED, has a rollback section, and is not an Alembic revision",
          "PROPOSED. NOT APPLIED" in s and "ROLLBACK" in s and not [n for n in git("ls-tree", "-r", "--name-only", a.integ_commit, "backend/alembic").decode().split("\n") if "job_run" in n])
doc = data["code/evidence/JOB_RUNS_DB_PROTECTION_PROPOSAL.md"].decode()
check("the proposal document: lock-after-reconciliation is only a compensation, state transitions, when to lock, backup, rollback, existing RUNNING jobs' manual evidence procedure, new-job prevention, and 'not applied'",
      all(k in doc for k in ("只是一道補償", "正常狀態轉換", "鎖定時機", "備份", "回退", "人工證據程序", "預防流程", "未套用")) and "不能把 Python 的 snapshot 單獨說成防竄改" in doc)

# ---------------------------------------------------------------- tests
say("")
say("== test outputs and isolation")
out = data["sandbox/sandbox_test_output.txt"].decode("utf-8", "replace").splitlines()
check(f"targeted run: {a.expect_targeted} passed, nothing failed or skipped, own compose project that left no container behind",
      any(re.search(rf"=+ {a.expect_targeted} passed", l) for l in out) and not [l for l in out if re.search(r" (FAILED|ERROR|SKIPPED)\b", l)]
      and any("containers left in the project after down: 0" in l for l in out) and any("aqtiso-bl-ev-testdb-1" in l for l in out[:3]))
check("the baseline tests ran: eleven pre-snapshot tampers, the 2065 reproduction, every-field comparison, no-baseline, embedded-state, CLI refusal tests",
      sum(1 for l in out if "test_job_baseline.py::test_a_job_or_scope_changed_before_the_first_snapshot" in l and " PASSED" in l) == 11
      and all(any(k in l and " PASSED" in l for l in out) for k in ("test_the_job_2065_baseline_is_reproduced", "test_every_field_of_the_job_2065_baseline", "test_a_job_without_a_baseline_cannot",
                                                                  "test_an_embedded_baseline_that_was_swapped", "test_a_missing_baseline_file_or_a_wrong_hash", "test_key_order_and_whitespace",
                                                                  "test_unknown_schema_unknown_tool_version", "test_a_baseline_without_a_pin")))
check("the nine after-snapshot tampers and the two proposal tests are in the same run as PASSED",
      sum(1 for l in out if "test_changing_the_job_row_after_the_reconciliation" in l and " PASSED" in l) == 9 and sum(1 for l in out if "test_job_runs_lock_proposal.py::" in l and " PASSED" in l) == 2)
mc2 = data["sandbox/mutation_check.txt"].decode("utf-8", "replace")
nfail = re.search(r"\b(\d+) failed\b", mc2)
check("mutation check recorded: with the baseline comparison switched off the pre-snapshot tamper tests fail (at least nine), and the file was restored",
      bool(nfail) and int(nfail.group(1)) >= 9 and mc2.count("FAILED tests/test_job_baseline.py::test_a_job_or_scope_changed_before_the_first_snapshot") >= 9 and "restored" in mc2.lower())
mlog = data.get("matrix/seed_matrix_integ.txt", b"").decode("utf-8", "replace")
runs = re.findall(r"integ seed=(\S+) project=(\S+) start", mlog)
conts = re.findall(r"container=(\S+) id=(\S+) created", mlog)
exits = re.findall(r"exit=(\d+) containers_left_after_down=(\d+)", mlog)
check("the matrix: five seeds, five different compose projects and database containers, all exit 0, none left behind, tested the integration commit",
      len(runs) == 5 and len({r[1] for r in runs}) == 5 and len(conts) == 5 and len({c[0] for c in conts}) == 5 and len({c[1] for c in conts}) == 5
      and exits == [("0", "0")] * 5 and "aqt-testdb-1" not in mlog and f"head={git('rev-parse', a.integ_commit).decode().strip()}" in mlog and "dirty=0" in mlog, str([r[0] for r in runs]))
names_by_seed = {}
for sd in ("unset", "0", "1", "15", "39"):
    t = data.get(f"matrix/integ/full_seed_{sd}.txt", b"").decode("utf-8", "replace").splitlines()
    names_by_seed[sd] = sorted(re.sub(r"\s*\[\s*\d+%\]\s*$", "", l) for l in t if " PASSED" in l)
    ok = bool(t) and re.search(rf"{a.expect_integ} passed", t[-1]) and "skipped" not in t[-1] and not [l for l in t if re.search(r" (FAILED|ERROR|SKIPPED)\b", l)]
    check(f"integration matrix seed={sd}: {a.expect_integ} passed, 0 failed, 0 skipped", bool(ok), t[-1].strip("= ")[:60] if t else "missing")
check("the five seeds ran the same tests, including the baseline tests", all(v == names_by_seed["unset"] for v in names_by_seed.values()) and len(names_by_seed["unset"]) == a.expect_integ
      and sum(1 for l in names_by_seed["unset"] if "test_job_baseline.py::" in l) >= 21)


def prod():
    r = subprocess.run(["docker", "inspect", "aqt-db-1", "aqt-api-1", "aqt-scheduler-1", "--format",
                        "{{.Name}} id={{.Id}} started_at={{.State.StartedAt}} restart_count={{.RestartCount}} image={{.Image}} status={{.State.Status}}"], capture_output=True)
    return sorted(l for l in r.stdout.decode().splitlines() if l.strip()), r.returncode


now, rc_ = prod()
before = sorted(l for l in open(a.prod_before, encoding="utf-8-sig").read().splitlines() if l.startswith("/aqt-"))
after = sorted(l for l in data["isolation/prod_containers_after.txt"].decode("utf-8-sig").splitlines() if l.startswith("/aqt-"))
check("production containers: id, start time, restart count, image, status identical in the snapshot before, the snapshot after, and a docker inspect now",
      rc_ == 0 and len(now) == 3 and now == before == after
      and sorted(l for l in data["isolation/prod_containers_before.txt"].decode("utf-8-sig").splitlines() if l.startswith("/aqt-")) == before)
say("   read-only: git show/diff/ls-tree/rev-parse/merge-base and docker inspect only")
_hd = git("rev-parse", "HEAD", cwd=a.integ).decode().strip()
check("the integration worktree is clean", git("status", "--short", cwd=a.integ).strip() == b"")
# time-point fix: the package is about --integ-commit (exists, checked above through git show/diff); today's HEAD may have moved on, but must still contain it
check("the integration commit of the package is HEAD or an ancestor of the current integration HEAD", subprocess.run([a.git, "merge-base", "--is-ancestor", a.integ_commit, "HEAD"], cwd=a.integ).returncode == 0, f"current HEAD {_hd[:12]}")
say("")
say(f"SUMMARY: {'ALL CHECKS PASSED' if not fails else str(len(fails)) + ' CHECK(S) FAILED'}")
for f in fails:
    say(f"   FAILED: {f}")
text = "\n".join(lines) + "\n"
open(a.out, "w", encoding="utf-8", newline="\n").write(text)
sys.stdout.buffer.write(text.encode("utf-8"))
sys.exit(1 if fails else 0)
