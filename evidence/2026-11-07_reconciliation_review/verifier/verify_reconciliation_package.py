"""Independent, read-only verifier for the reconciliation review package (the stuck 2026-11-02 daily_update, job 2065).

It does not read, import or trust any earlier verification output or manifest. It recomputes from the zip, from git and (read-only)
from docker:

  * the zip's CRC and every member's SHA-256 (the SHA256SUMS inside the zip is only compared)
  * every member that claims to be a copy of a file in git: byte for byte against the git blob of the integration commit / the review commit
  * the stored PRODUCTION evidence of job 2065: its row-by-row CSV is parsed again and the `rows_sha256` of the JSON is recomputed from
    it; per-dataset counts add up to 8,838; the payload hashes agree with the raw-file mirror listing
  * the code: reconcile.py contains exactly one INSERT and no UPDATE / DELETE / TRUNCATE / DDL; `record` is an audit service and checks
    for a prior reconciliation before and under a lock; the SQL listing and the diff are regenerated from git and compared
  * the sandbox evidence (before/after table audit, SQL issued, rejected modifications, trigger inventory, concurrency, readiness truth
    table) is re-read and checked against expectations written here, independently of the tests that produced it
  * the test outputs (targeted run and the five-seed matrix), the isolation of the runs, and the production containers (docker inspect)

Run it as a clean process:  python -I -B verify_reconciliation_package.py ...   It writes only --out.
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
p.add_argument("--integ-commit", required=True, help="the integration commit the code and the job-2065 files come from")
p.add_argument("--review-commit", required=True, help="the commit of the review branch the evidence files come from")
p.add_argument("--integ", required=True, help="integration worktree (must be clean and at --integ-commit or a doc-only descendant)")
p.add_argument("--prod-before", required=True)
p.add_argument("--out", required=True)
p.add_argument("--git", default="git")
p.add_argument("--expect-integ", type=int, required=True)
a = p.parse_args()
_STATE["out"] = a.out

lines, fails = [], []
_STATE["lines"] = lines
_STATE["fails"] = fails
R = "evidence/2026-11-07_reconciliation_review/"
J = "evidence/2026-11-05_job_2065_reconciliation/"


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


zb = _read(a.zip)
say("Reconciliation review package verifier (independent, read-only)")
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
if "SHA256SUMS.txt" in data:
    sums = dict(reversed(l.split("  ", 1)) for l in data["SHA256SUMS.txt"].decode().splitlines() if l)
    bad = [n for n in names if n != "SHA256SUMS.txt" and sums.get(n) != sha(data[n])]
    check("SHA256SUMS.txt equals the recomputed hash of every member", not bad and set(sums) == set(names) - {"SHA256SUMS.txt"}, str(bad[:4]))

# ---------------------------------------------------------------- what each member must be a copy of
CODE = ["backend/aqt/data/reconcile.py", "backend/aqt/data/integrity.py", "backend/aqt/cli.py", "backend/aqt/research/engine.py",
        "backend/alembic/versions/0005a_job_reconciliations.py", "backend/aqt/table_audit.py", "backend/aqt/schema_guard.py",
        "backend/tests/test_reconciliation.py", "backend/tests/test_reconciliation_review.py", "backend/tests/test_integration_cli_entries.py",
        "evidence/MIGRATION_PLAN_0004_0005.md"]
JOB_FILES = ["JOB_2065_INCIDENT.md", "verify_job_2065_production_readonly.json", "job_2065_row_by_row.csv", "raw_disk_mirror_sha256.txt",
             "reconciliation_ledger.jsonl", "sandbox_reconcile.sh", "sandbox_reconcile_log.txt", "scheduler_log_excerpt.txt", "PR9_REVIEW_NOTES.md"]
claims = {f"code/{c}": (a.integ_commit, c) for c in CODE}
claims |= {f"job_2065/original/{f}": (a.integ_commit, J + f) for f in JOB_FILES}
review_tree = [f for f in git("ls-tree", "-r", "--name-only", a.review_commit, R).decode().split("\n") if f]
MAP = {"RECONCILIATION_REVIEW.md": "RECONCILIATION_REVIEW.md", "REVIEW_STATUS.md": "REVIEW_STATUS.md",
       "READINESS_TRUTH_TABLE.md": "READINESS_TRUTH_TABLE.md", "job_2065/derived/identity_and_scope.json": "job_2065_identity_and_scope.json",
       "code/diff_main_to_integration.patch": "diff_main_to_integration.patch", "code/sql_listing.txt": "sql_listing.txt",
       "verifier/verify_reconciliation_package.py": "verifier/verify_reconciliation_package.py"}
claims |= {k: (a.review_commit, R + v) for k, v in MAP.items()}
for f in review_tree:
    rel = f[len(R):]
    if rel.startswith("sandbox_evidence/"):
        claims["sandbox/" + rel[len("sandbox_evidence/"):]] = (a.review_commit, f)
    elif rel == "sandbox_test_output.txt":
        claims["sandbox/sandbox_test_output.txt"] = (a.review_commit, f)
    elif rel.startswith("matrix/"):
        claims["matrix/" + rel[len("matrix/"):]] = (a.review_commit, f)
    elif rel.startswith("isolation/"):
        claims["isolation/" + rel[len("isolation/"):]] = (a.review_commit, f)
claims["isolation/INCIDENT_SHARED_TESTDB_DEADLOCK.md"] = (a.review_commit, "evidence/2026-11-05_institutional_pit/isolation/INCIDENT_SHARED_TESTDB_DEADLOCK.md")
claims["isolation/prod_containers_before.txt"] = (a.review_commit, R + "prod_containers_before.txt")
claims["isolation/prod_containers_after.txt"] = (a.review_commit, R + "prod_containers_after.txt")
generated = {"SHA256SUMS.txt"}
missing = sorted(k for k in claims if k not in data)
extra = sorted(n for n in names if n not in claims and n not in generated)
check("no MISSING members (claimed, absent)", not missing, str(missing[:6]))
check("no EXTRA members (present, claimed by nothing)", not extra, str(extra[:6]))
_stop_if_missing(missing)
ok_list, differ = [], []
for k, (c, path) in sorted(claims.items()):
    if k in data:
        (ok_list if blob(c, path) == data[k] else differ).append(k)
check(f"{len(ok_list)} members are byte-identical to their git blob", not differ, f"differ={differ[:6]}")

# ---------------------------------------------------------------- the stored production evidence of job 2065
say("")
say("== production evidence of job 2065 (stored, read-only run of 2026-11-05) -- recomputed")
pj = _jl(data["job_2065/original/verify_job_2065_production_readonly.json"], "the stored job 2065 evidence")
_known_version(pj["method_version"], "the stored job 2065 evidence")
check("the evidence is about job 2065, a daily_update left RUNNING, data date 2026-11-02, started 22:15 (Taipei)",
      pj["job_run_id"] == 2065 and pj["job_status_in_job_runs"] == "RUNNING" and pj["data_date"] == "2026-11-02" and pj["started_at"].startswith("2026-11-02 22:15:00"))
ds = pj["datasets"]
check("eight datasets, each ok, hash verified, status 200 / OK, no mismatch, no duplicate, nothing missing or extra",
      len(ds) == 8 and all(d["ok"] and d["sha256_verified"] and d["http_status"] == 200 and d["parse_status"] == "OK" and d["value_mismatches"] == 0
                           and d["payload_duplicate_records"] == 0 and d["stored_duplicate_rows"] == 0 and not d["in_payload_not_stored"]
                           and not d["stored_not_in_payload"] for d in ds))
check("payload records = stored rows = rows from this payload, per dataset", all(d["payload_records"] == d["stored_rows"] == d["stored_rows_from_this_payload"] for d in ds))
total = sum(d["payload_records"] for d in ds)
check("the row total is 8,838 and rows_compared = rows_matching = 8,838", total == 8838 == pj["rows_compared"] == pj["rows_matching"], str(total))
rows = []
for r in csv.DictReader(io.StringIO(data["job_2065/original/job_2065_row_by_row.csv"].decode("utf-8"))):
    rows.append({"dataset": r["dataset"], "code": r["code"], "raw_payload_id": int(r["raw_payload_id"]),
                 "stored_raw_payload_id": int(r["stored_raw_payload_id"]) if r["stored_raw_payload_id"] else None, "fields": int(r["fields"]),
                 "payload_sha256": r["payload_sha256"] or None, "stored_sha256": r["stored_sha256"] or None, "match": r["match"] == "True"})
check("the row-by-row CSV has 8,838 rows, all matching", len(rows) == 8838 and all(r["match"] for r in rows))
check("rows_sha256 of the JSON is recomputed from the CSV", hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest() == pj["rows_sha256"], pj["rows_sha256"][:16])
by_ds = {}
for r in rows:
    by_ds[r["dataset"]] = by_ds.get(r["dataset"], 0) + 1
check("rows per dataset in the CSV equal the payload record counts of the JSON", by_ds == {d["dataset"]: d["payload_records"] for d in ds}, str(by_ds))
mirror = {}
for l in data["job_2065/original/raw_disk_mirror_sha256.txt"].decode().splitlines():
    t = l.split()
    if len(t) >= 4 and t[0].isdigit():
        mirror[int(t[0])] = (t[1], t[2], t[3])
check("the raw-file mirror lists the eight payloads, database hash = file hash, MATCH, and the hash is the one in the JSON",
      all(d["raw_payload_id"] in mirror and mirror[d["raw_payload_id"]][0] == mirror[d["raw_payload_id"]][1] == d["sha256"] and mirror[d["raw_payload_id"]][2] == "MATCH" for d in ds))
scope = pj["written_scope"]["rows_by_table"]
check("write scope by table as documented (prices 2,407, institutional 2,227, margin 2,224, valuations 1,980, indices 267, corporate actions 1)",
      (scope["daily_prices"], scope["institutional_trades"], scope["margin_trades"], scope["valuations"], scope["market_indices"], scope["corporate_actions"])
      == (2407, 2227, 2224, 1980, 267, 1) and scope["financial_statements"] == scope["monthly_revenues"] == scope["trading_restrictions"] == 0)
check("every check of the evidence is true and the outcome is DATA_COMPLETE", all(pj["checks"].values()) and pj["outcome"] == "DATA_COMPLETE", str(pj["checks"]))
derived = _jl(data["job_2065/derived/identity_and_scope.json"])
check("the derived identity file repeats the original (hashes of the two source files, outcome, totals)",
      derived["source_files_sha256"]["verify_job_2065_production_readonly.json"] == sha(data["job_2065/original/verify_job_2065_production_readonly.json"])
      and derived["source_files_sha256"]["job_2065_row_by_row.csv"] == sha(data["job_2065/original/job_2065_row_by_row.csv"])
      and derived["outcome"] == pj["outcome"] and derived["rows_compared"] == 8838)

# ---------------------------------------------------------------- the code
say("")
say("== code of the integration commit")
src = data["code/backend/aqt/data/reconcile.py"].decode()
tree = ast.parse(src)
parents = {c: n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
sqls = []
for n in ast.walk(tree):
    if isinstance(n, (ast.Constant, ast.JoinedStr)) and not isinstance(parents.get(n), ast.JoinedStr):
        txt = n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) else ast.unparse(n) if isinstance(n, ast.JoinedStr) else None
        if txt and not (isinstance(parents.get(n), ast.Expr)) and re.search(r"\b(SELECT|INSERT INTO|UPDATE|DELETE FROM|TRUNCATE|ALTER|DROP|CREATE)\b", txt):
            sqls.append((n.lineno, re.sub(r"\s+", " ", txt)))
blob_sql = " ".join(s for _, s in sqls)
check("reconcile.py: no UPDATE, DELETE, TRUNCATE, ALTER, DROP or CREATE in any SQL string", not re.search(r"\b(UPDATE|DELETE|TRUNCATE|ALTER|DROP|CREATE)\b", blob_sql))
check("reconcile.py: exactly one INSERT, into job_reconciliations", len(re.findall(r"INSERT INTO", blob_sql)) == 1 and "INSERT INTO job_reconciliations" in blob_sql)
fn = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
deco = lambda f: [ast.unparse(d) for d in fn[f].decorator_list]  # noqa: E731
check("record, verify_daily_job, ledger_verify and ledger_append are audit services", all("audit_only" in deco(f) for f in ("record", "verify_daily_job", "ledger_verify", "ledger_append")))
rec = ast.unparse(fn["record"])
check("record() looks for a prior reconciliation before verifying, and again under an advisory lock before the INSERT",
      rec.count("_prior(") == 2 and "pg_advisory_xact_lock" in rec and rec.index("_prior(") < rec.index("verify_daily_job") < rec.index("pg_advisory_xact_lock") < rec.rindex("_prior(") < rec.index("INSERT INTO"))
mig = data["code/backend/alembic/versions/0005a_job_reconciliations.py"].decode()
check("0005a: append-only row trigger (UPDATE OR DELETE), statement trigger for TRUNCATE, outcome check, unique job + evidence hash",
      "BEFORE UPDATE OR DELETE" in mig and "BEFORE TRUNCATE" in mig and "DATA_COMPLETE" in mig and "uq_job_reconciliations_job_evidence" in mig)
cli = data["code/backend/aqt/cli.py"].decode()
check("the command line turns a refusal into an exit with a message on both reconcile-job paths", cli.count("reconcile-job refused") == 2)
importers = []
for path in [f for f in git("ls-tree", "-r", "--name-only", a.integ_commit, "backend/aqt").decode().split("\n") if f.endswith(".py")]:
    for node in ast.walk(ast.parse(blob(a.integ_commit, path).decode("utf-8"))):
        mods = [node.module] if isinstance(node, ast.ImportFrom) and node.module else [x.name for x in node.names] if isinstance(node, ast.Import) else []
        if any(m == "aqt.data.reconcile" for m in mods) or (isinstance(node, ast.ImportFrom) and node.module == "aqt.data" and any(x.name == "reconcile" for x in node.names)):
            importers.append(path)
check("only aqt/cli.py imports the reconciliation module (not the scheduler, API, pipeline)", sorted(set(importers)) == ["backend/aqt/cli.py"], str(sorted(set(importers))))
listing = []
for path in ("backend/aqt/data/reconcile.py", "backend/aqt/data/integrity.py"):
    t = ast.parse(blob(a.integ_commit, path).decode())
    par = {c: n for n in ast.walk(t) for c in ast.iter_child_nodes(n)}
    for n in ast.walk(t):
        if isinstance(n, (ast.Constant, ast.JoinedStr)) and not isinstance(par.get(n), ast.JoinedStr) and not isinstance(par.get(n), ast.Expr):
            txt = n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) else ast.unparse(n) if isinstance(n, ast.JoinedStr) else None
            if txt and re.search(r"\b(SELECT|INSERT INTO|SET TRANSACTION)\b", txt):
                listing.append(f"{path}:{n.lineno}: " + re.sub(r"\s+", " ", txt).strip())
listing.sort(key=lambda s: (s.split(":")[0], int(s.split(":")[1])))
stored = data["code/sql_listing.txt"].decode().split("\n")
check("the SQL listing in the package equals one regenerated from the integration commit", [l for l in stored if l.startswith("backend/")] == listing, f"{len(listing)} statements")
diff = git("diff", "cbd07ba6773285cfe12cc49aa014f157542da988", a.integ_commit, "--", *CODE[:7])
check("the diff against main in the package equals one regenerated from git (after CRLF normalisation)", diff.replace(b"\r\n", b"\n") == data["code/diff_main_to_integration.patch"].replace(b"\r\n", b"\n"))

# ---------------------------------------------------------------- the sandbox evidence
say("")
say("== sandbox evidence (re-read; expectations written here)")
S = lambda n: _jl(data["sandbox/" + n])  # noqa: E731
ba = S("before_after_table_audit.json")
changed = [t for t in ba["before"] if ba["before"][t] != ba["after"].get(t)]
check("before/after table audit: only job_reconciliations differs; it goes from 0 to 1 row; every other table keeps rows and content hash",
      changed == ["job_reconciliations"] and ba["before"]["job_reconciliations"]["rows"] == 0 and ba["after"]["job_reconciliations"]["rows"] == 1 and len(ba["before"]) >= 40,
      f"{len(ba['before'])} tables")
sq = S("sql_issued_by_record.json")
check("record() issued only SELECT, one SET TRANSACTION READ ONLY and ONE insert into job_reconciliations", sq["statement_kinds"].get("INSERT") == 1 and set(sq["statement_kinds"]) <= {"SELECT", "SET", "INSERT"}
      and sum(1 for s in sq["statements"] if s.upper().startswith("INSERT INTO JOB_RECONCILIATIONS")) == 1 and not any(re.match(r"(UPDATE|DELETE|TRUNCATE)", s, re.I) for s in sq["statements"]), str(sq["statement_kinds"]))
rj = S("rejected_modification_attempts.json")
check("UPDATE, DELETE and TRUNCATE of job_reconciliations and raw_payloads were all rejected by the database, with the database's own message",
      len(rj["attempts"]) >= 7 and all(x["rejected"] and x["message"] for x in rj["attempts"]) and {x["table"] for x in rj["attempts"]} == {"job_reconciliations", "raw_payloads"}
      and sum(1 for x in rj["attempts"] if x["table"] == "job_reconciliations" and "append-only" in x["message"]) == 4)
check("honest finding recorded: job_runs has no trigger and a probe UPDATE of it would be accepted (rolled back)", rj["job_runs_has_no_trigger"] and rj["an_update_of_job_runs_would_be_accepted_by_the_database"])
ti = S("trigger_inventory.json")
tg = [t for t in ti["triggers"] if t["table_name"] == "job_reconciliations"]
check("trigger inventory: job_reconciliations has a ROW trigger on UPDATE and DELETE and a STATEMENT trigger on TRUNCATE",
      any(t["level"] == "ROW" and t["on_update"] and t["on_delete"] for t in tg) and any(t["level"] == "STATEMENT" and t["on_truncate"] for t in tg))
check("trigger inventory: the audit tables of trading and research are protected as well", {"trade_decisions", "fills", "cash_ledger", "order_events", "reviews", "strategy_stage_changes", "raw_payloads"} <= set(ti["tables_with_triggers"]))
cc = S("concurrent_record_outcome.json")
check("two records of one job at the same moment: one ok, one refused", sorted(r[0] for r in cc["results"]) == ["ok", "refused"], str(cc["results"]))
imp = S("who_imports_the_reconciliation_module.json")
check("the sandbox run also found that only aqt/cli.py imports the module", imp["importers"] == ["aqt/cli.py"])
scen = {}
for n in data:
    m = re.match(r"sandbox/truth_table_(.+)\.json$", n)
    if m:
        scen[m.group(1)] = _jl(data[n])
check("nine readiness scenarios are present", len(scen) == 9 and sorted(k[0] for k in scen) == list("ABCDEFGHI"), str(sorted(scen)))


def usable(t):
    return {k: v for k, v in sorted(t["usable_end_dates"].items())}


kind = {"A": "all", "C": "all", "B": "cut", "H": "cut", "I": "cut", "D": "none", "E": "none", "F": "none", "G": "none"}
ok_all = True
for k, t in sorted(scen.items()):
    u = usable(t)
    ends = sorted(u)
    kd = kind[k[0]]
    if kd == "all":
        good = t["technical_backtest_ready"] is True and t["technical_ready_through"] == ends[-2] and [u[e] for e in ends] == [True] * (len(ends) - 1) + [False]
    elif kd == "cut":
        th = t["technical_ready_through"]
        good = t["technical_backtest_ready"] is False and th is not None and all(u[e] == (e <= th) for e in ends)
    else:
        good = t["technical_backtest_ready"] is False and t["technical_ready_through"] is None and not any(u.values())
    if k[0] == "G":
        good = good and t["quality_status"] == "UNREVIEWED"
    ok_all &= good
    say(f"   {k:62s} ready={t['technical_backtest_ready']!s:5s} through={t['technical_ready_through']} usable_ends={[e for e in ends if u[e]]}")
check("every scenario behaves as the truth table says (usable only up to the first unreconciled problem day; none when data is missing or the quality is unreviewed; nothing after the checked window)", ok_all)
th = {k[0]: t["technical_ready_through"] for k, t in scen.items()}
check("two stuck days with only the later one reconciled is cut earlier than one stuck day (I before B)", th["I"] < th["B"] and th["B"] == th["H"] < th["A"])

# ---------------------------------------------------------------- tests, isolation, production containers
say("")
say("== test outputs and isolation")
out = data["sandbox/sandbox_test_output.txt"].decode("utf-8", "replace").splitlines()
check("targeted run: 64 passed, nothing failed, in its own compose project that left no container behind",
      any(re.search(r"=+ 64 passed", l) for l in out) and not [l for l in out if re.search(r" (FAILED|ERROR)\b", l)] and any("containers left in the project after down: 0" in l for l in out)
      and any("aqtiso-recon-ev-testdb-1" in l for l in out[:3]))
need = ["test_a_reconciliation_adds_exactly_one_immutable_row_and_changes_no_other_table", "test_recording_issues_only_selects_and_a_single_insert_into_job_reconciliations",
        "test_the_database_rejects_update_delete_and_truncate_of_the_audit_rows_and_shows_what_it_does_not_protect",
        "test_a_second_record_of_the_same_job_is_refused_and_writes_nothing", "test_two_records_of_one_job_at_the_same_moment_produce_one_row",
        "test_the_command_line_refuses_a_second_record_and_the_read_only_path_writes_nothing", "test_the_module_cannot_even_express_an_update_or_a_delete_and_nothing_else_imports_it",
        "test_a_second_record_cannot_contradict_the_first_even_when_the_data_changed_in_between", "test_the_interim_ledger_file_can_repeat_but_never_makes_a_date_usable"]
need += [f"test_readiness_truth_table[{k}]" for k in sorted(scen)]
check("every named review test is in the targeted output as PASSED", all(any(n in l and "PASSED" in l for l in out) for n in need),
      str([n for n in need if not any(n in l and "PASSED" in l for l in out)][:3]))
mlog = data.get("matrix/seed_matrix_integ.txt", b"").decode("utf-8", "replace")
runs = re.findall(r"integ seed=(\S+) project=(\S+) start", mlog)
conts = re.findall(r"container=(\S+) id=(\S+) created", mlog)
exits = re.findall(r"exit=(\d+) containers_left_after_down=(\d+)", mlog)
check("the matrix: five seeds, five different compose projects and database containers, all exit 0, none left behind", len(runs) == 5 and len({r[1] for r in runs}) == 5
      and len(conts) == 5 and len({c[0] for c in conts}) == 5 and len({c[1] for c in conts}) == 5 and exits == [("0", "0")] * 5 and "aqt-testdb-1" not in mlog, str([r[0] for r in runs]))
names_by_seed = {}
for sd in ("unset", "0", "1", "15", "39"):
    t = data.get(f"matrix/integ/full_seed_{sd}.txt", b"").decode("utf-8", "replace").splitlines()
    names_by_seed[sd] = sorted(re.sub(r"\s*\[\s*\d+%\]\s*$", "", l) for l in t if " PASSED" in l)
    ok = bool(t) and re.search(rf"{a.expect_integ} passed", t[-1]) and not [l for l in t if re.search(r" (FAILED|ERROR|SKIPPED)\b", l)]
    check(f"integration matrix seed={sd}: {a.expect_integ} passed, 0 failed, 0 skipped", bool(ok), t[-1].strip("= ")[:60] if t else "missing")
check("the five seeds ran the same tests", all(v == names_by_seed["unset"] for v in names_by_seed.values()) and len(names_by_seed["unset"]) == a.expect_integ)
check("the review tests are in the matrix too", all(any(n in l for l in names_by_seed["unset"]) for n in need))


def prod():
    r = subprocess.run(["docker", "inspect", "aqt-db-1", "aqt-api-1", "aqt-scheduler-1", "--format",
                        "{{.Name}} id={{.Id}} started_at={{.State.StartedAt}} restart_count={{.RestartCount}} image={{.Image}} status={{.State.Status}}"], capture_output=True)
    return sorted(l for l in r.stdout.decode().splitlines() if l.strip()), r.returncode


now, rc = prod()
before = sorted(l for l in open(a.prod_before, encoding="utf-8-sig").read().splitlines() if l.startswith("/aqt-"))
after = sorted(l for l in data["isolation/prod_containers_after.txt"].decode("utf-8-sig").splitlines() if l.startswith("/aqt-"))
check("production containers: id, start time, restart count, image, status are identical in the snapshot before, the snapshot after, and a docker inspect now",
      rc == 0 and len(now) == 3 and now == before == after and [l.split()[1] for l in before] == [l.split()[1] for l in sorted(l for l in data["isolation/prod_containers_before.txt"].decode("utf-8-sig").splitlines() if l.startswith("/aqt-"))])
say("   read-only: git show/diff/ls-tree/rev-parse and docker inspect only")
iw = git("status", "--short", cwd=a.integ).strip()
check("the integration worktree is clean", iw == b"")
say("")
say(f"SUMMARY: {'ALL CHECKS PASSED' if not fails else str(len(fails)) + ' CHECK(S) FAILED'}")
for f in fails:
    say(f"   FAILED: {f}")
text = "\n".join(lines) + "\n"
open(a.out, "w", encoding="utf-8", newline="\n").write(text)
sys.stdout.buffer.write(text.encode("utf-8"))
sys.exit(1 if fails else 0)
