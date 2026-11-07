"""Independent, read-only verifier for the job-run snapshot review package (tamper DETECTION for job_runs).

It does not read, import or trust any earlier verification output or manifest, and it does not import the code under review: the hash
contract is re-implemented here from the written contract. It recomputes from the zip, from git and (read-only) from docker:

  * the zip's CRC and every member's SHA-256; every member that claims to be a copy of a file in git, byte for byte; MISSING / EXTRA members
  * that the earlier packages (the 61-member reconciliation zip, the PIT zip) and the earlier evidence still exist unchanged
  * the snapshot contract: golden vector, the sandbox snapshot (no null, sorted, UTC microseconds, eight datasets) recomputed with this file's own
    canonicaliser, the stored production evidence of job 2065 (identity, eight dataset scopes, fields that are NOT available)
  * the code: job_snapshot.py issues only SELECT; reconcile.py still has exactly one INSERT and no UPDATE/DELETE; integrity.py issues no write
    statement of its own and uses the snapshot audit before trusting a reconciliation; who imports what
  * the tamper evidence (nine tampers, the unchanged control, delete, legacy record, invalid states) against expectations written HERE
  * the proposal: not applied, committed database untouched
  * the test outputs (targeted and five-seed matrix), mutation check, isolation and the production containers (docker inspect)

Run as a clean process:  python -I -B verify_snapshot_package.py ...   It writes only --out.
"""
import argparse
import hashlib
import io
import json
import re
import subprocess
import sys
import zipfile
import ast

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
R = "evidence/2026-11-07_job_snapshot_review/"
J = "evidence/2026-11-05_job_2065_reconciliation/"
PREV_INTEG = "8e77d745dacfdf2152a1c6ef3cfd4107bdedd1f8"
OLD_ZIPS = {"data/reports/PIT_institutional_review.zip": "87d152182a0b435771ec6d99d169f6139d0698e3c6dfe09fc249f3262ee77844",
            "data/reports/RECONCILIATION_review.zip": "21a99990fb1975b044b5964941ef1d2a0952e22c8c0b4f4d6a4a6239e7d41c8d"}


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


def canon(o):  # the written contract, re-implemented: sorted keys, no spaces, ASCII, no NaN
    return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def has_null(o):
    if o is None:
        return True
    if isinstance(o, dict):
        return any(has_null(v) for v in o.values())
    if isinstance(o, list):
        return any(has_null(v) for v in o)
    return False


zb = _read(a.zip)
say("Job-run snapshot review package verifier (independent, read-only)")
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

# ---------------------------------------------------------------- what each member must be a copy of
CODE = ["backend/aqt/data/job_snapshot.py", "backend/aqt/data/reconcile.py", "backend/aqt/data/integrity.py",
        "backend/tests/test_job_snapshot.py", "backend/tests/test_job_runs_lock_proposal.py", "backend/tests/test_reconciliation_review.py",
        "backend/tests/test_reconciliation.py", "backend/ops/proposed_job_runs_lock.sql", "evidence/JOB_RUNS_DB_PROTECTION_PROPOSAL.md",
        "evidence/MIGRATION_PLAN_0004_0005.md", "TASKS.md", "CHANGELOG.md"]
JOB_FILES = ["JOB_2065_INCIDENT.md", "verify_job_2065_production_readonly.json", "job_2065_row_by_row.csv", "raw_disk_mirror_sha256.txt",
             "reconciliation_ledger.jsonl", "sandbox_reconcile.sh", "sandbox_reconcile_log.txt", "scheduler_log_excerpt.txt", "PR9_REVIEW_NOTES.md"]
claims = {f"code/{c}": (a.integ_commit, c) for c in CODE}
claims |= {f"job_2065/original/{f}": (a.integ_commit, J + f) for f in JOB_FILES}
MAP = {"SNAPSHOT_REVIEW.md": "SNAPSHOT_REVIEW.md", "REVIEW_STATUS.md": "REVIEW_STATUS.md", "TAMPER_RESULTS.md": "TAMPER_RESULTS.md",
       "code/diff_previous_to_snapshot.patch": "diff_previous_to_snapshot.patch", "verifier/verify_snapshot_package.py": "verifier/verify_snapshot_package.py",
       "sandbox/mutation_check.txt": "mutation_check.txt", "job_2065/derived/job_2065_snapshot_mapping.json": "sandbox_evidence/job_2065_snapshot_mapping.json"}
claims |= {k: (a.review_commit, R + v) for k, v in MAP.items()}
for f in [x for x in git("ls-tree", "-r", "--name-only", a.review_commit, R).decode().split("\n") if x]:
    rel = f[len(R):]
    if rel.startswith("sandbox_evidence/") and rel != "sandbox_evidence/job_2065_snapshot_mapping.json":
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

# ---------------------------------------------------------------- earlier packages and evidence are kept
say("")
say("== earlier evidence is kept")
for path, want in OLD_ZIPS.items():
    try:
        got = sha(open(f"{a.repo}/{path}", "rb").read())
    except OSError as e:
        got = str(e)
    check(f"{path} still exists with SHA-256 {want[:16]}...", got == want, got[:16])
old = zipfile.ZipFile(f"{a.repo}/data/reports/RECONCILIATION_review.zip")
check("the previous reconciliation package still has its 61 members", len([n for n in old.namelist() if not n.endswith('/')]) == 61)
tree = set(git("ls-tree", "-r", "--name-only", a.review_commit).decode().split("\n"))
for must in ("evidence/2026-11-07_reconciliation_review/RECONCILIATION_REVIEW.md", "evidence/2026-11-07_reconciliation_review/verifier_output/verifier_output.txt",
             "evidence/2026-11-05_institutional_pit/isolation/INCIDENT_SHARED_TESTDB_DEADLOCK.md"):
    check(f"{must} is still in the review branch", must in tree)
check("the earlier failed / interrupted matrix evidence is still in the review branch",
      any("INTERRUPTED" in git("show", f"{a.review_commit}:{t}").decode("utf-8", "replace") for t in tree if re.search(r"seed_matrix_.*\.txt$", t)) or
      any("interrupt" in t.lower() or "failed" in t.lower() for t in tree if t.startswith("evidence/2026-11-05_institutional_pit/")))

# ---------------------------------------------------------------- the snapshot contract (re-implemented here)
say("")
say("== snapshot contract")
S = lambda n: _jl(data["sandbox/" + n])  # noqa: E731
golden = S("snapshot_golden.json")
GOLDEN_BODY = ('{"data_date":"2026-11-02","dataset_scope":[{"dataset":"tpex_quotes","payload_sha256":"' + "b" * 64 + '","raw_payload_id":15732},'
               '{"dataset":"twse_quotes","payload_sha256":"' + "a" * 64 + '","raw_payload_id":15731}],"datasets_without_payload":["twse_valuation"],'
               '"end_state":"UNFINISHED","job_name":"daily_update","job_run_id":2065,"params":{"date":"2026-11-02"},"result":{},'
               '"schema":"aqt.job_run_snapshot/1","started_at":"2026-11-02T14:15:00.198818Z","status":"RUNNING"}')
check("golden vector: the body stored by the test equals the body written in this verifier, and its SHA-256 is recomputed here",
      golden["canonical_body"] == GOLDEN_BODY and golden["sha256"] == sha(GOLDEN_BODY.encode()) and canon(_jl(GOLDEN_BODY)) == GOLDEN_BODY)
check("golden vector: 22:15:00.198818+08:00 is 14:15:00.198818Z (UTC, microseconds), unfinished job has no finished_at and no null",
      '"started_at":"2026-11-02T14:15:00.198818Z"' in GOLDEN_BODY and "finished_at" not in GOLDEN_BODY and not has_null(_jl(GOLDEN_BODY)))
se = S("sandbox_snapshot_in_evidence.json")
snap = se["job_run_snapshot"]
check("a real (sandbox) reconciliation snapshot: canonical body and SHA-256 recomputed here; the stored body is the canonical one",
      canon(snap) == se["canonical_body"] and sha(canon(snap).encode()) == se["job_run_snapshot_sha256"])
check("that snapshot contains no null anywhere, its times are UTC with microseconds, and it is the RUNNING / UNFINISHED job without finished_at",
      not has_null(snap) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z", snap["started_at"]) and snap["status"] == "RUNNING"
      and snap["end_state"] == "UNFINISHED" and "finished_at" not in snap and snap["schema"] == "aqt.job_run_snapshot/1")
scope = snap["dataset_scope"]
check("eight datasets, sorted by name, each with an integer payload id and a 64-hex sha256, none without payload",
      len(scope) == 8 and [x["dataset"] for x in scope] == sorted(x["dataset"] for x in scope) and snap["datasets_without_payload"] == []
      and all(isinstance(x["raw_payload_id"], int) and re.fullmatch(r"[0-9a-f]{64}", x["payload_sha256"]) for x in scope)
      and {x["dataset"] for x in scope} == {f"{m}_{d}" for m in ("twse", "tpex") for d in ("quotes", "institutional", "margin", "valuation")})
# the same snapshot shuffled / re-serialised must hash the same
shuffled = _jl(json.dumps(snap, sort_keys=False)); shuffled["dataset_scope"] = sorted(snap["dataset_scope"], key=lambda x: -x["raw_payload_id"])
shuffled["dataset_scope"].sort(key=lambda x: x["dataset"])
check("key order and re-serialisation do not change the hash", sha(canon(dict(reversed(list(shuffled.items()))) ).encode()) == se["job_run_snapshot_sha256"])
rv = _jl(blob(a.integ_commit, J + "verify_job_2065_production_readonly.json"), "the stored job 2065 evidence")
_known_version(rv["method_version"], "the stored job 2065 evidence")

# ---------------------------------------------------------------- job 2065
say("")
say("== job 2065 (stored read-only production evidence of 2026-11-05; nothing was queried again)")
m = _jl(data["job_2065/derived/job_2065_snapshot_mapping.json"])
check("the stored evidence identifies job 2065: RUNNING, data date 2026-11-02, started 22:15:00.198818 +08:00, the only RUNNING daily_update of that day",
      rv["job_run_id"] == 2065 and rv["job_status_in_job_runs"] == "RUNNING" and rv["data_date"] == "2026-11-02" and rv["started_at"] == "2026-11-02 22:15:00.198818+08:00"
      and [j["id"] for j in rv["same_day_jobs"] if j["status"] == "RUNNING"] == [2065])
want_scope = sorted(({"dataset": d["dataset"], "raw_payload_id": d["raw_payload_id"], "payload_sha256": d["sha256"]} for d in rv["datasets"]), key=lambda x: x["dataset"])
check("the eight dataset scopes in the mapping are recomputed from the stored evidence (ids, sha256; eight distinct payloads)",
      m["dataset_scope"] == want_scope and len(want_scope) == 8 and len({x["raw_payload_id"] for x in want_scope}) == 8 and all(d["ok"] and d["sha256_verified"] for d in rv["datasets"]))
check("the fields derivable from the stored evidence are right (UTC microsecond start time, UNFINISHED, result {})",
      m["fields_derivable_from_the_stored_evidence"] == {"data_date": "2026-11-02", "end_state": "UNFINISHED", "job_run_id": 2065, "result": {},
                                                          "started_at": "2026-11-02T14:15:00.198818Z", "status": "RUNNING"})
absent = [k for k in ("job_name", "params", "finished_at", "error", "schedule_identifier") if k not in rv]
check("job_name, params, finished_at, error and a schedule identifier are NOT in the stored evidence, and the mapping says so (nothing invented)",
      sorted(absent) == sorted(m["fields_NOT_in_the_stored_evidence (never invented, never hashed from it)"]) and {"job_name", "params", "schedule_identifier"} <= set(absent))
partial = sha(canon({"available": m["fields_derivable_from_the_stored_evidence"], "dataset_scope": want_scope}).encode())
check("the partial identity hash is recomputed here and is labelled as NOT the snapshot hash", partial == m["partial_identity_sha256_NOT_the_snapshot_hash"])

# ---------------------------------------------------------------- the code
say("")
say("== code of the integration commit")


def sql_strings(path):
    t = ast.parse(blob(a.integ_commit, path).decode())
    par = {c: n for n in ast.walk(t) for c in ast.iter_child_nodes(n)}
    out = []
    for n in ast.walk(t):
        if isinstance(n, (ast.Constant, ast.JoinedStr)) and not isinstance(par.get(n), ast.JoinedStr) and not isinstance(par.get(n), ast.Expr):
            txt = n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) else ast.unparse(n) if isinstance(n, ast.JoinedStr) else None
            if txt and re.search(r"\b(SELECT|INSERT|UPDATE|DELETE|TRUNCATE|ALTER|DROP|CREATE|SET)\b", txt):
                out.append(re.sub(r"\s+", " ", txt))
    return " | ".join(out)


js_sql = sql_strings("backend/aqt/data/job_snapshot.py")
check("job_snapshot.py: its SQL is SELECT only (no INSERT, UPDATE, DELETE, TRUNCATE, ALTER, DROP, CREATE)",
      "SELECT" in js_sql and not re.search(r"\b(INSERT|UPDATE|DELETE|TRUNCATE|ALTER|DROP|CREATE)\b", js_sql))
rc_sql = sql_strings("backend/aqt/data/reconcile.py")
check("reconcile.py: still exactly one INSERT (into job_reconciliations) and no UPDATE, DELETE, TRUNCATE, ALTER, DROP, CREATE",
      len(re.findall(r"INSERT INTO", rc_sql)) == 1 and "INSERT INTO job_reconciliations" in rc_sql and not re.search(r"\b(UPDATE|DELETE|TRUNCATE|ALTER|DROP|CREATE)\b", rc_sql))
ig = blob(a.integ_commit, "backend/aqt/data/integrity.py").decode()
ig_sql = sql_strings("backend/aqt/data/integrity.py")
check("integrity.py: no UPDATE, DELETE, TRUNCATE, ALTER, DROP statement of its own", not re.search(r"\b(UPDATE|DELETE|TRUNCATE|ALTER|DROP)\b", ig_sql.replace("DO UPDATE", "")))
check("integrity.py calls the snapshot audit before any reconciliation can clear a day, and the cleared days require a usable snapshot",
      ig.index("job_snapshot.audit(") < ig.index("reconciled_days\"] = [r | done") and 'a["latest_for_job"] and a["usable"]' in ig and "RECONCILIATION_SNAPSHOT_MISMATCH" in ig)
check("the verdict gives an untrusted DATA_COMPLETE reconciliation a dated gap (so technical_ready_through retreats to the day before)",
      "tampered_days" in ig and "not a[\"usable\"]" in ig)
rc = blob(a.integ_commit, "backend/aqt/data/reconcile.py").decode()
check("reconcile.py: METHOD_VERSION is 2026-11-07.3 and the evidence carries job_run_snapshot and its sha256; an unsnapshottable job is NotReconcilable",
      'METHOD_VERSION = "2026-11-07.3"' in rc and '"job_run_snapshot": snapshot, "job_run_snapshot_sha256"' in rc and "cannot be snapshotted" in rc)
jsrc = blob(a.integ_commit, "backend/aqt/data/job_snapshot.py").decode()
check("the contract in the code: sorted keys, (',', ':') separators, ASCII, allow_nan=False, UTC microsecond format, naive time refused",
      'sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False' in jsrc and "%Y-%m-%dT%H:%M:%S.%fZ" in jsrc and "not timezone-aware" in jsrc)
importers = {}
for path in [f for f in git("ls-tree", "-r", "--name-only", a.integ_commit, "backend/aqt").decode().split("\n") if f.endswith(".py")]:
    for node in ast.walk(ast.parse(blob(a.integ_commit, path).decode("utf-8"))):
        mods = [node.module] if isinstance(node, ast.ImportFrom) and node.module else [x.name for x in node.names] if isinstance(node, ast.Import) else []
        for target in ("reconcile", "job_snapshot"):
            if any(mm == f"aqt.data.{target}" for mm in mods) or (isinstance(node, ast.ImportFrom) and node.module == "aqt.data" and any(x.name == target for x in node.names)):
                importers.setdefault(target, set()).add(path)
check("only aqt/cli.py imports the reconciliation module; only reconcile.py and integrity.py import the snapshot module",
      importers.get("reconcile") == {"backend/aqt/cli.py"} and importers.get("job_snapshot") == {"backend/aqt/data/reconcile.py", "backend/aqt/data/integrity.py"}, str(importers))
diff = git("diff", PREV_INTEG, a.integ_commit, "--", *CODE[:3])
check("the diff against the previous integration commit in the package equals one regenerated from git", diff.replace(b"\r\n", b"\n") == data["code/diff_previous_to_snapshot.patch"])
check("the previous integration commit is an ancestor (history was not rewritten)", subprocess.run([a.git, "merge-base", "--is-ancestor", PREV_INTEG, a.integ_commit], cwd=a.repo).returncode == 0)

# ---------------------------------------------------------------- the tamper evidence
say("")
say("== tamper evidence (expectations written here, independent of the tests)")
EXPECT = {  # name: (fields that must differ or None, ready-through index in the 5 dates, class)
    "status_only": (None, 2, "status"), "status_and_end_time": ({"status", "end_state", "finished_at"}, 2, "status"),
    "start_time_by_one_microsecond": ({"started_at"}, 2, "time"), "end_time_added": ({"end_state", "finished_at"}, 2, "time"),
    "scope_params_extended": ({"params"}, 2, "scope"), "result_written": ({"result"}, 2, "scope"),
    "data_date_moved_earlier": ({"data_date", "params"}, 1, "data date"), "job_name": ({"job_name"}, 2, "name"), "error_text_added": ({"error_sha256"}, 2, "error")}
classes = {c for _, _, c in EXPECT.values()}
check("the four kinds of tamper the review asked for are all covered (status, time, scope, data date)", {"status", "time", "scope", "data date"} <= classes)
all_ok = True
for name, (fields, ix, cls) in sorted(EXPECT.items()):
    t = S(f"sandbox_tamper_{name}.json")
    dates = sorted(t["end_dates_usable"])
    through = dates[ix]
    aud = t["audit"]
    good = (t["database_accepted_the_update"] is True and aud["state"] == "MISMATCH" and aud["usable"] is False and t["technical_backtest_ready"] is False
            and t["technical_ready_through"] == through and len(dates) == 5
            and all(t["end_dates_usable"][d] == (d <= through) for d in dates)
            and any("RECONCILIATION_SNAPSHOT_MISMATCH" in g for g in t["gaps"])
            and t["tables_changed_by_the_tamper"] == ["job_runs"] and t["tables_changed_by_integrity_and_readiness"] == ["system_state"]
            and t["reconciliation_rows_unchanged"] is True and t["job_row_before"] != t["job_row_after"] and t["job_row_before"][2] == "RUNNING"
            and t["statements_issued_by_the_check"]["UPDATE"] == 0 and t["statements_issued_by_the_check"]["DELETE"] == 0
            and t["statements_issued_by_the_check"]["INSERT"] >= 1 and t["statements_issued_by_the_check"]["SELECT"] > 10)
    if fields is None:
        good = good and aud["differing_fields"] is None and "cannot be turned into a snapshot" in aud["why"] and aud["current_sha256"] is None
    else:
        good = good and set(aud["differing_fields"]) == fields and aud["current_sha256"] not in (None, aud["expected_sha256"])
    all_ok &= good
    say(f"   {name:34s} accepted={t['database_accepted_the_update']} state={aud['state']} ready={t['technical_backtest_ready']} through={t['technical_ready_through']} fields={aud['differing_fields']}")
check("nine tampers: the database accepted each UPDATE; each one was detected (MISMATCH, not usable), readiness false, ready-through retreats to the day before the "
      "job's data date (two days before when the data date itself was moved), no later end date is usable; only job_runs changed by the tamper and only system_state by the check; "
      "reconciliation rows identical; the check issued no UPDATE or DELETE", all_ok)
un = S("sandbox_unchanged_job_usable.json")
check("control: the unchanged job is MATCH, usable, ready through the last date, and the check wrote only system_state",
      un["audit"]["state"] == "MATCH" and un["audit"]["usable"] and un["audit"]["expected_sha256"] == un["audit"]["current_sha256"] and un["verdict"]["ready"] is True
      and un["tables_changed_by_the_check"] == ["system_state"])
dl = S("sandbox_job_delete_rejected.json")
check("deleting the job row is rejected by the database (foreign key), and the note says the same protection does not exist for UPDATE", dl["rejected"] and "foreign key" in dl["message"].lower() + dl["note"].lower())
lg = S("sandbox_legacy_record_without_snapshot.json")
check("a reconciliation without a snapshot is NO_SNAPSHOT and clears nothing", lg["state"] == "NO_SNAPSHOT" and lg["ready"] is False)
iv = S("sandbox_invalid_states.json")
check("an edited snapshot body is SNAPSHOT_INVALID, a missing hash is NO_SNAPSHOT, a vanished job is JOB_MISSING",
      iv == {"snapshot_edited": "SNAPSHOT_INVALID", "hash_missing": "NO_SNAPSHOT", "job_missing": "JOB_MISSING"})
pr = S("proposal_job_runs_lock_in_rolled_back_transaction.json")
check("the proposed DB-side lock: NOT applied (no trigger, no function, no reconciliation row left); the real lifecycle was allowed; nine other cases refused by the database",
      pr["NOT_APPLIED"] is True and pr["committed_database_afterwards"] == {"job_runs_triggers": [], "aqt_job_runs_functions": [], "job_reconciliations_rows": 0}
      and pr["results"]["real_lifecycle_insert_then_one_update"] == "allowed" and len(pr["results"]) == 9
      and all(v and v != "allowed" for k, v in pr["results"].items() if k != "real_lifecycle_insert_then_one_update"))
sqlp = data["code/backend/ops/proposed_job_runs_lock.sql"].decode()
check("the proposal file says PROPOSED / NOT APPLIED, is not an Alembic revision, and has a rollback section",
      "PROPOSED. NOT APPLIED" in sqlp and "ROLLBACK" in sqlp and not [n for n in git("ls-tree", "-r", "--name-only", a.integ_commit, "backend/alembic").decode().split("\n") if "job_runs_lock" in n])
doc = data["code/evidence/JOB_RUNS_DB_PROTECTION_PROPOSAL.md"].decode()
check("the proposal document covers state transitions, when to lock, upgrade, backup, rollback and existing RUNNING jobs, and says it is not applied",
      all(k in doc for k in ("狀態轉換", "何時才可以鎖定", "升級", "備份", "回退", "既有 RUNNING", "未套用")) and "不是" in doc)

# ---------------------------------------------------------------- tests, mutation, isolation, production containers
say("")
say("== test outputs and isolation")
out = data["sandbox/sandbox_test_output.txt"].decode("utf-8", "replace").splitlines()
check(f"targeted run: {a.expect_targeted} passed, nothing failed or skipped, own compose project that left no container behind",
      any(re.search(rf"=+ {a.expect_targeted} passed", l) for l in out) and not [l for l in out if re.search(r" (FAILED|ERROR|SKIPPED)\b", l)]
      and any("containers left in the project after down: 0" in l for l in out) and any("aqtiso-snap-ev-testdb-1" in l for l in out[:3]))
snap_tests = [l for l in out if l.startswith("tests/test_job_snapshot.py::") and " PASSED" in l]
check("40 tests of test_job_snapshot.py and the proposal test passed in that run (incl. nine tamper cases, golden vector, key order, timezone, missing field)",
      len(snap_tests) == 40 and sum(1 for l in out if "test_job_runs_lock_proposal.py::" in l and " PASSED" in l) == 1
      and sum(1 for l in snap_tests if "test_changing_the_job_row_after_the_reconciliation" in l) == 9
      and any("golden" in l for l in snap_tests) and any("job_2065_is_uniquely_identified" in l for l in snap_tests))
mc = data["sandbox/mutation_check.txt"].decode("utf-8", "replace")
check("mutation check recorded: with the detection switched off, the nine tamper tests and the no-snapshot test fail (10 failed), and the file was restored",
      re.search(r"\b10 failed\b", mc) is not None and mc.count("FAILED tests/test_job_snapshot.py") == 10 and "restored" in mc.lower())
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
    skipped = [l for l in t if re.search(r" SKIPPED\b", l)]
    ok = bool(t) and re.search(rf"{a.expect_integ} passed, 1 skipped", t[-1]) and not [l for l in t if re.search(r" (FAILED|ERROR)\b", l)] \
        and len(skipped) == 1 and "test_job_2065_is_uniquely_identified" in skipped[0]
    check(f"integration matrix seed={sd}: {a.expect_integ} passed, 0 failed, exactly 1 skipped (the job 2065 evidence test: its evidence directory is not in the image; it passed in the targeted run)",
          bool(ok), t[-1].strip("= ")[:60] if t else "missing")
check("the five seeds ran the same tests, including 39 of the 40 snapshot tests and the proposal test", all(v == names_by_seed["unset"] for v in names_by_seed.values()) and len(names_by_seed["unset"]) == a.expect_integ
      and sum(1 for l in names_by_seed["unset"] if "test_job_snapshot.py::" in l) == 39 and sum(1 for l in names_by_seed["unset"] if "test_job_runs_lock_proposal.py::" in l) == 1)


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
