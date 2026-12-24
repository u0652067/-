"""Privilege check of the PROPOSED research role and database-side interface, in a PostgreSQL that exists only for this run.

Run it on the host (needs the docker CLI, not the repository's test containers):
    python backend/ops/privilege_check.py --out privilege_check_output.txt

What it does, every time from scratch:
  1. writes a throw-away compose file in a temp folder and starts ONE new project (aqtiso-priv-<time>-<random>) with ONE postgres:16
     container (no published port, no volume of the repository, nothing shared with any other project, container or database)
  2. creates in it: a minimal schema (the five restricted or derived tables with the columns the functions use, and one stub table
     for every other table named in ops/research_role.sql), a throw-away owner role and a throw-away unprivileged login, and a little
     SYNTHETIC test data. NO Alembic, no repository migration.
  3. applies ops/research_role.sql as it is, then the DDL of alembic/proposed/0005c_research_api.py as it is (its upgrade() is run
     against a recorder, and the recorded statements are executed), then makes the throw-away owner the owner of the functions
  4. connects AS aqt_research with its password and records the evidence: has_table_privilege / has_function_privilege /
     has_schema_privilege, and the real refusals (SELECT and INSERT on each of the five tables, creating objects, switching role)
     and the real answers of the three functions (time range, cut-off, whitelist, missing arguments)
  5. removes the project (down -v) and checks that no container, volume or network of it is left, and that the production containers
     are exactly as they were

This shows the proposal is FEASIBLE and behaves as designed in a disposable database. It does NOT establish C3: nothing is applied to
any real database, the application does not call the functions, and a research process that also holds the application login is not
restricted by any of this. Exit code 0 only if every check passed.
"""
import argparse
import importlib.util
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
FIVE = ("institutional_trades", "margin_trades", "valuations", "raw_payloads", "data_quality_issues")
PROD = ("aqt-db-1", "aqt-api-1", "aqt-scheduler-1")
log: list[str] = []
results: list[tuple[str, bool, str]] = []


def say(s: str = "") -> None:
    log.append(s)
    print(s, flush=True)


def check(name: str, ok: bool, detail: str = "") -> bool:
    results.append((name, bool(ok), detail))
    say(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  -- {detail}" if detail else ""))
    return bool(ok)


def sh(args, input_text=None, mask=()):
    r = subprocess.run(args, input=input_text, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def prod_snapshot() -> list[str]:
    rc, out, _ = sh(["docker", "inspect", *PROD, "--format",
                     "{{.Name}} id={{.Id}} started_at={{.State.StartedAt}} restart_count={{.RestartCount}} image={{.Image}} status={{.State.Status}}"])
    return sorted(l for l in out.splitlines() if l.strip()) if rc == 0 else [f"inspect failed rc={rc}"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    project = f"aqtiso-priv-{int(time.time())}-{uuid.uuid4().hex[:6]}"
    pw_super, pw_research, pw_other = (secrets.token_hex(8) for _ in range(3))
    say("PRIVILEGE CHECK OF THE PROPOSED RESEARCH ROLE AND DATABASE-SIDE INTERFACE (disposable PostgreSQL)")
    say("This does NOT establish C3. Nothing is applied to any real database.")
    say(f"project  : {project}   started {time.strftime('%Y-%m-%d %H:%M:%S %z')}")
    before = prod_snapshot()
    say("production containers before (read-only docker inspect):")
    for l in before:
        say("   " + l)
    tmp = tempfile.mkdtemp(prefix="aqt-priv-")
    cf = os.path.join(tmp, "compose.yml")
    open(cf, "w", encoding="utf-8").write(
        f"name: {project}\nservices:\n  pg:\n    image: postgres:16\n    environment:\n      POSTGRES_PASSWORD: {pw_super}\n"
        "      POSTGRES_DB: privcheck\n    healthcheck:\n      test: [\"CMD-SHELL\", \"pg_isready -U postgres -d privcheck\"]\n"
        "      interval: 2s\n      timeout: 3s\n      retries: 40\n")
    base = ["docker", "compose", "-p", project, "-f", cf]
    ok_all = True
    try:
        rc, out, err = sh(base + ["up", "-d", "--wait"])
        check("a new compose project with one postgres container started", rc == 0, f"rc={rc} {err[-120:] if rc else ''}")
        if rc != 0:
            return finish(a.out, project, base, before, tmp, False)
        _, cid, _ = sh(base + ["ps", "-q", "pg"])
        say(f"database container of this project: {project}-pg-1  id={cid[:12]}")

        def psql(user, password, sql=None, stdin=None, vars_=()):
            cmd = base + ["exec", "-T", "-e", f"PGPASSWORD={password}", "pg", "psql", "-h", "127.0.0.1", "-U", user, "-d", "privcheck",
                          "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1"]
            for v in vars_:
                cmd += ["-v", v]
            if sql is not None:
                cmd += ["-c", sql]
            return sh(cmd, input_text=stdin)

        S = lambda sql: psql("postgres", pw_super, sql)  # noqa: E731
        R = lambda sql: psql("aqt_research", pw_research, sql)  # noqa: E731

        # ---- the role SQL, parsed for the tables it names
        role_sql = open(os.path.join(HERE, "research_role.sql"), encoding="utf-8").read()
        code = re.sub(r"--[^\n]*", "", role_sql)
        named = set()
        for m in re.finditer(r"GRANT\s+(?:SELECT|INSERT)\s+ON\s+(.*?)\s+TO\s+aqt_research", code, re.I | re.S):
            named |= {t.strip() for t in m.group(1).split(",") if t.strip()}
        stubs = sorted(named - set(FIVE))
        granted_select = set()
        for m in re.finditer(r"GRANT\s+SELECT\s+ON\s+(.*?)\s+TO\s+aqt_research", code, re.I | re.S):
            granted_select |= {t.strip() for t in m.group(1).split(",") if t.strip()}
        granted_insert = set()
        for m in re.finditer(r"GRANT\s+INSERT\s+ON\s+(.*?)\s+TO\s+aqt_research", code, re.I | re.S):
            granted_insert |= {t.strip() for t in m.group(1).split(",") if t.strip()}

        # ---- minimal schema and synthetic data (no Alembic)
        ddl = ["CREATE ROLE aqt_owner NOLOGIN",
               f"CREATE ROLE aqt_outsider LOGIN PASSWORD '{pw_other}'",
               "CREATE TABLE raw_payloads (id bigint PRIMARY KEY, source varchar(32) NOT NULL, dataset varchar(64) NOT NULL, url text, "
               "data_date date, fetched_at timestamptz NOT NULL, http_status int, sha256 varchar(64) NOT NULL, content_gz bytea NOT NULL, "
               "parse_status varchar(8))",
               "CREATE TABLE data_quality_issues (id bigint PRIMARY KEY, check_name varchar(64), severity varchar(8), dataset varchar(64), "
               "security_id int, trade_date date, classification varchar(32), blocks_backtest boolean DEFAULT false, "
               "known_at timestamptz NOT NULL, effective_at timestamptz NOT NULL, detection_method varchar(32) DEFAULT 'AUTO_RULE')"]
        ddl += [f"CREATE TABLE {t} (id bigserial PRIMARY KEY, secret text)" for t in FIVE[:3]]
        ddl += [f"CREATE TABLE {t} (id bigserial PRIMARY KEY, note text)" for t in stubs]
        ddl += ["GRANT SELECT ON raw_payloads, data_quality_issues TO aqt_owner"]
        for stmt in ddl:
            rc, _, err = S(stmt)
            if rc:
                check(f"setup: {stmt[:60]}", False, err[-150:])
                return finish(a.out, project, base, before, tmp, False)
        P = lambda i, ds, src, dd, fa, st=200, ps="OK": (  # noqa: E731
            f"INSERT INTO raw_payloads VALUES ({i},'{src}','{ds}','t','{dd}','{fa}',{st},'{'0' * 64}','\\x00','{ps}')")
        rows = [P(1, "twse_institutional", "twse", "2026-11-02", "2026-11-02 17:45+08"),
                P(2, "twse_institutional", "twse", "2026-11-02", "2026-11-02 22:15+08"),
                P(3, "twse_institutional", "twse", "2026-11-03", "2026-11-03 09:00+08"),
                P(4, "twse_institutional", "twse", "2026-12-31", "2026-11-02 17:50+08"),
                P(5, "twse_institutional", "twse", "2026-01-02", "2026-11-02 17:51+08"),
                P(6, "twse_institutional", "tpex", "2026-11-02", "2026-11-02 17:52+08"),
                P(7, "twse_margin", "twse", "2026-11-02", "2026-11-02 17:53+08"),
                P(8, "twse_institutional", "twse", "2026-11-02", "2026-11-02 17:54+08", st=500),
                P(9, "twse_institutional", "twse", "2026-11-02", "2026-11-02 17:55+08", ps="ERROR")]
        Q = lambda i, ds, k, e: f"INSERT INTO data_quality_issues (id, check_name, severity, dataset, known_at, effective_at) VALUES ({i},'c','ERROR','{ds}','{k}','{e}')"  # noqa: E731
        rows += [Q(1, "daily_prices", "2026-11-02 17:00+08", "2026-11-02 17:00+08"),
                 Q(2, "daily_prices", "2026-11-02 22:00+08", "2026-11-02 22:00+08"),
                 Q(3, "institutional_trades", "2026-11-02 17:00+08", "2026-11-02 17:00+08"),
                 Q(4, "an_undeclared_dataset", "2026-11-02 17:00+08", "2026-11-02 17:00+08"),
                 Q(5, "market_indices", "2026-11-02 17:00+08", "2026-11-02 17:00+08"),
                 Q(6, "daily_prices", "2026-11-02 17:00+08", "2026-11-02 23:00+08"),
                 "INSERT INTO institutional_trades (secret) VALUES ('rule-timed data research must never read')",
                 "INSERT INTO margin_trades (secret) VALUES ('x')", "INSERT INTO valuations (secret) VALUES ('x')"]
        for stmt in rows:
            rc, _, err = S(stmt)
            if rc:
                check("setup: synthetic data", False, err[-150:])
                return finish(a.out, project, base, before, tmp, False)
        check("minimal schema (five restricted or derived tables + stubs) and synthetic data created without Alembic", True,
              f"{len(stubs)} stub tables, 9 payloads, 6 quality rows")

        # ---- apply research_role.sql as it is
        rc, out, err = psql("postgres", pw_super, stdin=role_sql, vars_=[f"research_password={pw_research}"])
        check("ops/research_role.sql applied as it is", rc == 0, err[-200:])
        # ---- apply the proposal's DDL as it is (upgrade() against a recorder)
        rec: list[str] = []

        class Recorder:
            @staticmethod
            def execute(sql):
                rec.append(sql)
        # the proposal file starts with `from alembic import op`; Alembic is NOT used and not needed: a stand-in module whose `op`
        # only records the SQL strings is put in its place, and the recorded strings are what gets executed
        import types
        fake = types.ModuleType("alembic")
        fake.op = Recorder
        sys.modules["alembic"] = fake
        spec = importlib.util.spec_from_file_location("p0005c", os.path.join(BACKEND, "alembic", "proposed", "0005c_research_api.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.upgrade()
        create_stmts = [s for s in rec if s.lstrip().upper().startswith(("CREATE SCHEMA", "CREATE OR REPLACE FUNCTION"))]
        grant_stmts = [s for s in rec if s not in create_stmts]
        for s in create_stmts:
            rc, _, err = psql("postgres", pw_super, stdin=s)
            if rc:
                check("proposal DDL: " + s.strip()[:50], False, err[-200:])
                ok_all = False
        for f in mod.FUNCTIONS:
            rc, _, err = S(f"ALTER FUNCTION research_api.{f} OWNER TO aqt_owner")
            if rc:
                check("owner of research_api." + f, False, err[-150:])
        for s in grant_stmts:
            rc, _, err = psql("postgres", pw_super, stdin=s)
            if rc:
                check("proposal grant: " + s.strip()[:50], False, err[-200:])
                ok_all = False
        check("the proposal's DDL and grants applied as they are; the throw-away aqt_owner owns the three functions", ok_all)

        # ---- A. catalog evidence
        say("")
        say("== has_table_privilege('aqt_research', <table>, <privilege>) for the five restricted or derived tables")
        privs = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
        bad = []
        for t in FIVE:
            row = []
            for pv in privs:
                _, v, _ = S(f"SELECT has_table_privilege('aqt_research', 'public.{t}', '{pv}')")
                row.append(f"{pv}={v}")
                if v != "f":
                    bad.append(f"{t}:{pv}")
            say(f"   {t:22s} " + " ".join(row))
        check("aqt_research has NO privilege of any kind on any of the five tables", not bad, str(bad))
        say("")
        say("== the tables aqt_research may use (from research_role.sql)")
        bad = []
        for t in sorted(granted_select):
            _, v, _ = S(f"SELECT has_table_privilege('aqt_research', 'public.{t}', 'SELECT')")
            if v != "t":
                bad.append(f"{t}:SELECT")
        for t in sorted(granted_insert):
            _, v, _ = S(f"SELECT has_table_privilege('aqt_research', 'public.{t}', 'INSERT')")
            _, u, _ = S(f"SELECT has_table_privilege('aqt_research', 'public.{t}', 'UPDATE') OR has_table_privilege('aqt_research', 'public.{t}', 'DELETE')")
            if v != "t" or u != "f":
                bad.append(f"{t}:INSERT/UPDATE/DELETE")
        say(f"   SELECT on {len(granted_select)} tables, INSERT (never UPDATE/DELETE) on {len(granted_insert)} tables")
        check("aqt_research reads the allowlist tables, inserts into its own record tables, and can neither update nor delete", not bad, str(bad))
        say("")
        say("== function and schema privileges")
        bad = []
        for f in mod.FUNCTIONS:
            _, r_, _ = S(f"SELECT has_function_privilege('aqt_research', 'research_api.{f}', 'EXECUTE')")
            _, o_, _ = S(f"SELECT has_function_privilege('aqt_outsider', 'research_api.{f}', 'EXECUTE')")
            _, acl, _ = S(f"SELECT proacl::text FROM pg_proc WHERE oid = 'research_api.{f}'::regprocedure")
            say(f"   research_api.{f}: aqt_research EXECUTE={r_}  aqt_outsider EXECUTE={o_}  acl={acl}")
            if r_ != "t" or o_ != "f" or re.search(r"(^|[{,])=", acl):  # an entry without a role name is PUBLIC
                bad.append(f)
        check("aqt_research can EXECUTE the three functions; an unprivileged login and PUBLIC cannot", not bad, str(bad))
        _, usage, _ = S("SELECT has_schema_privilege('aqt_research', 'research_api', 'USAGE'), has_schema_privilege('aqt_research', 'research_api', 'CREATE')")
        say(f"   schema research_api: USAGE,CREATE for aqt_research = {usage}")
        check("aqt_research has USAGE but not CREATE on research_api", usage == "t|f", usage)
        _, secdef, _ = S("SELECT string_agg(proname || '=' || prosecdef::text || ':' || pg_get_userbyid(proowner), ', ' ORDER BY proname) FROM pg_proc WHERE pronamespace = 'research_api'::regnamespace")
        say(f"   SECURITY DEFINER / owner: {secdef}")
        check("the three functions are SECURITY DEFINER and owned by the throw-away owner, not by a superuser",
              secdef.count("=true:aqt_owner") == 3, secdef)

        # ---- D. what really happens as aqt_research
        say("")
        say("== connected AS aqt_research: the real refusals")
        _, who, _ = R("SELECT current_user, session_user")
        say(f"   current_user|session_user = {who}")
        check("the connection is really aqt_research", who == "aqt_research|aqt_research", who)
        refused_all = True
        for t in FIVE:
            for verb, sql in (("SELECT", f"SELECT count(*) FROM {t}"), ("INSERT", f"INSERT INTO {t} DEFAULT VALUES"),
                              ("UPDATE", f"UPDATE {t} SET id = id"), ("DELETE", f"DELETE FROM {t}")):
                rc, out, err = R(sql)
                good = rc != 0 and "permission denied" in err
                refused_all &= good
                say(f"   {verb:6s} {t:22s} rc={rc} -> {err.splitlines()[0] if err else '(no error!) ' + out}")
        check("SELECT, INSERT, UPDATE and DELETE on each of the five tables are refused by the database (permission denied)", refused_all)
        for label, sql, needle in (
                ("creating a function in research_api", "CREATE FUNCTION research_api.evil() RETURNS int LANGUAGE sql AS 'SELECT 1'", "permission denied"),
                ("dropping research_api", "DROP SCHEMA research_api CASCADE", "must be owner"),
                ("taking the owner role", "SET ROLE aqt_owner", "permission denied"),
                ("creating a table in public", "CREATE TABLE public.evil (x int)", "permission denied"),
                ("changing a function's owner", "ALTER FUNCTION research_api.raw_payload_marker(date, date, timestamptz) OWNER TO aqt_research", "must be owner"),
                ):
            rc, out, err = R(sql)
            say(f"   {label}: rc={rc} -> {err.splitlines()[0] if err else '(no error!)'}")
            check(f"as aqt_research, {label} is refused", rc != 0 and needle in err, err.splitlines()[0] if err else "no error")
        # GRANT by a non-owner is only a WARNING in PostgreSQL ("no privileges were granted"), so what matters is the state afterwards
        rc, out, err = R("GRANT SELECT ON raw_payloads TO aqt_research")
        say(f"   granting itself SELECT on raw_payloads: rc={rc} -> {(err or out or '(silent)').splitlines()[0]}")
        _, v, _ = S("SELECT has_table_privilege('aqt_research', 'public.raw_payloads', 'SELECT')")
        rc2, _, err2 = R("SELECT count(*) FROM raw_payloads")
        check("after trying to grant itself SELECT on raw_payloads, aqt_research still cannot read it", v == "f" and rc2 != 0 and "permission denied" in err2, f"has_table_privilege={v}")

        # ---- E. the functions as aqt_research
        say("")
        say("== connected AS aqt_research: the three functions (window 2026-10-01 < data_date <= 2026-11-03)")
        win = "DATE '2026-10-01', DATE '2026-11-03'"

        def ids(sql):
            rc, out, err = R(sql)
            return (rc, [x for x in out.split() if x] if rc == 0 else err)

        cases = [
            ("observed_payloads at 2026-11-02 18:00", f"SELECT id FROM research_api.observed_payloads('twse_institutional', {win}, TIMESTAMPTZ '2026-11-02 18:00+08') ORDER BY data_date", ["1"]),
            ("observed_payloads at 2026-11-02 22:15 (the revision)", f"SELECT id FROM research_api.observed_payloads('twse_institutional', {win}, TIMESTAMPTZ '2026-11-02 22:15+08') ORDER BY data_date", ["2"]),
            ("observed_payloads at 2026-11-03 10:00", f"SELECT id FROM research_api.observed_payloads('twse_institutional', {win}, TIMESTAMPTZ '2026-11-03 10:00+08') ORDER BY data_date", ["2", "3"]),
            ("observed_payloads before anything was fetched", f"SELECT id FROM research_api.observed_payloads('twse_institutional', {win}, TIMESTAMPTZ '2026-11-02 17:00+08')", []),
            ("raw_payload_marker at 18:00 (outside-window rows 4 and 5, wrong source/dataset/status rows 6-9 do not count)", f"SELECT research_api.raw_payload_marker({win}, TIMESTAMPTZ '2026-11-02 18:00+08')", ["1"]),
            ("raw_payload_marker at 22:15", f"SELECT research_api.raw_payload_marker({win}, TIMESTAMPTZ '2026-11-02 22:15+08')", ["2"]),
            ("raw_payload_marker at 2026-11-03 10:00", f"SELECT research_api.raw_payload_marker({win}, TIMESTAMPTZ '2026-11-03 10:00+08')", ["3"]),
            ("raw_payload_marker with a window that excludes the day", "SELECT research_api.raw_payload_marker(DATE '2026-11-03', DATE '2026-11-09', TIMESTAMPTZ '2026-11-02 18:00+08')", []),
            ("quality_issues at 2026-11-02 18:00 (declared datasets, known and in effect)", "SELECT id FROM research_api.quality_issues(TIMESTAMPTZ '2026-11-02 18:00+08') ORDER BY id", ["1", "5"]),
            ("quality_issues at 2026-11-02 23:30", "SELECT id FROM research_api.quality_issues(TIMESTAMPTZ '2026-11-02 23:30+08') ORDER BY id", ["1", "2", "5", "6"]),
        ]
        for label, sql, want in cases:
            rc, got = ids(sql)
            check(f"function result: {label}", rc == 0 and got == want, f"got={got} want={want}")
        refusals = [
            ("observed_payloads without a cutoff", f"SELECT * FROM research_api.observed_payloads('twse_institutional', {win}, NULL)"),
            ("observed_payloads without since", "SELECT * FROM research_api.observed_payloads('twse_institutional', NULL, DATE '2026-11-03', now())"),
            ("observed_payloads with a reversed range", "SELECT * FROM research_api.observed_payloads('twse_institutional', DATE '2026-11-03', DATE '2026-10-01', now())"),
            ("observed_payloads for a dataset outside the whitelist", f"SELECT * FROM research_api.observed_payloads('twse_margin', {win}, now())"),
            ("observed_payloads for the table name itself", f"SELECT * FROM research_api.observed_payloads('raw_payloads', {win}, now())"),
            ("raw_payload_marker without a cutoff", f"SELECT research_api.raw_payload_marker({win}, NULL)"),
            ("raw_payload_marker without as_of", "SELECT research_api.raw_payload_marker(DATE '2026-10-01', NULL, now())"),
            ("raw_payload_marker with an empty range", "SELECT research_api.raw_payload_marker(DATE '2026-11-03', DATE '2026-11-03', now())"),
            ("quality_issues without a cutoff", "SELECT * FROM research_api.quality_issues(NULL)"),
        ]
        for label, sql in refusals:
            rc, out, err = R(sql)
            check(f"function refusal: {label}", rc != 0 and "PIT revision-time risk" in err, err.splitlines()[0] if err else "no error")
        say("")
        say("== what the throw-away database returned to the research login through the functions never contains the restricted rows")
        rc, out, err = R(f"SELECT count(*) FROM research_api.observed_payloads('twse_institutional', {win}, now()) WHERE id IN (4,5,6,7,8,9)")
        check("the rows that are out of window, from another source or dataset, failed or unparsed are never returned", rc == 0 and out == "0", out or err)
        rc, out, err = R("SELECT count(*) FROM research_api.quality_issues(now()) WHERE dataset NOT IN ('daily_prices','corporate_actions','trading_restrictions','market_indices')")
        check("quality_issues never returns a flag about a restricted or undeclared dataset", rc == 0 and out == "0", out or err)
    except Exception as e:  # never leave the project behind
        check("unexpected exception", False, repr(e))
    return finish(a.out, project, base, before, tmp, True)


def finish(out_path, project, base, before, tmp, started) -> int:
    say("")
    say("== teardown (project-scoped `down -v`) and verification")
    rc, _, err = sh(base + ["down", "-v", "--remove-orphans"])
    check("the project was removed with its volume", rc == 0, err[-150:])
    for kind, cmd in (("containers", ["docker", "ps", "-a", "-q", "--filter", f"label=com.docker.compose.project={project}"]),
                      ("volumes", ["docker", "volume", "ls", "-q", "--filter", f"label=com.docker.compose.project={project}"]),
                      ("networks", ["docker", "network", "ls", "-q", "--filter", f"label=com.docker.compose.project={project}"])):
        _, out, _ = sh(cmd)
        check(f"no {kind} of the project are left", out == "", out)
    try:
        for f in os.listdir(tmp):
            os.remove(os.path.join(tmp, f))
        os.rmdir(tmp)
    except OSError:
        pass
    after = prod_snapshot()
    say("production containers after (read-only docker inspect):")
    for l in after:
        say("   " + l)
    check("the production containers (id, start time, restart count, image, status) are identical before and after", before == after)
    failed = [n for n, ok, _ in results if not ok]
    say("")
    say(f"SUMMARY: {'ALL ' + str(len(results)) + ' CHECKS PASSED' if not failed else str(len(failed)) + ' CHECK(S) FAILED'}")
    for n in failed:
        say(f"   FAILED: {n}")
    say("This shows the proposal is feasible and behaves as designed in a disposable database. It does NOT establish C3.")
    open(out_path, "w", encoding="utf-8", newline="\n").write("\n".join(log) + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
