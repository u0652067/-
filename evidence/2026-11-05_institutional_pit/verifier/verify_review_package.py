"""Independent, read-only verifier for the PIT review package.

It does not read, import or trust any earlier manifest, SHA256SUMS conclusion or "verified" statement. Everything is
recomputed from the zip and from git:

  * SHA-256 of every zip member and of the zip itself
  * for every member that claims to be a copy of a file in git: the git blob at --commit, compared byte for byte
  * the set of files each rule expects (taken from git, or from the fixed lists below) against the set found:
    MISSING (expected, not in the zip) and EXTRA (in the zip, claimed by no rule)
  * the temporary integration worktree: HEAD, cleanliness, the fix-up patch and the conflict resolutions regenerated
    from git and compared with the stored copies, and the "unchanged versus PR" claims
  * the test outputs: PASSED counts, failures, name lists across the five seeds

It never writes anywhere except --out (the report) and --list (the list of blob-identical members), and it does not
modify the repository, the worktrees or the zip. Run it as a clean process:  python -I -B verify_review_package.py ...
"""
import argparse
import hashlib
import io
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
p.add_argument("--commit", required=True, help="the commit the zip was built at")
p.add_argument("--integ", required=True, help="temporary integration worktree")
p.add_argument("--old-integ", required=True, help="previous integration worktree (must be untouched)")
p.add_argument("--out", required=True)
p.add_argument("--list", required=True)
p.add_argument("--git", default="git")
p.add_argument("--integ-head", required=True)
p.add_argument("--prod-before", required=True, help="read-only docker inspect snapshot taken before the isolated runs")
p.add_argument("--expect-pit", type=int, required=True)
p.add_argument("--expect-integ", type=int, required=True)
a = p.parse_args()
_STATE["out"] = a.out

E = "evidence/2026-11-05_institutional_pit/"
lines, fails = [], []
_STATE["lines"] = lines
_STATE["fails"] = fails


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
        raise Fatal(f"git {' '.join(args)} failed: {r.stderr.decode('utf-8', 'replace')[:200]}")
    return r.stdout


def blob(path):
    return git("show", f"{a.commit}:{path}")


def blob_id(path):
    return git("rev-parse", f"{a.commit}:{path}").decode().strip()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def norm(b):
    b = b.replace(b"\r\n", b"\n")
    return b[3:] if b.startswith(b"\xef\xbb\xbf") else b


# ---------------------------------------------------------------- the zip itself
zbytes = _read(a.zip)
say("PIT review package verifier (independent, read-only)")
say(f"zip      : {a.zip}")
say(f"zip size : {len(zbytes)}")
say(f"zip SHA-256 : {sha(zbytes)}")
say(f"commit   : {git('rev-parse', a.commit).decode().strip()}")
say(f"python   : {sys.version.split()[0]}  isolated={sys.flags.isolated}")
say("")
zf = _open_zip(zbytes)
check("zip CRC (testzip)", zf.testzip() is None)
members = [n for n in zf.namelist() if not n.endswith("/")]
check("no duplicate member names", len(members) == len(set(members)), f"{len(members)} members")
data = {n: zf.read(n) for n in members}
_need_list(data)
msha = {n: sha(b) for n, b in data.items()}

# ---------------------------------------------------------------- what each rule expects
claimed = {}     # member -> git path it must equal
expected = {}    # rule -> set of members expected
generated = {"README.md", "REVIEW_SUMMARY.md", "SHA256SUMS.txt"}


def rule(name, mapping):
    expected[name] = set(mapping)
    claimed.update(mapping)


names = [x.strip().strip('"') for x in git("diff", "--name-only", f"origin/main...{a.commit}").decode().split("\n") if x.strip()]
rule("02_changed_files (git diff --name-only origin/main...commit)", {f"02_changed_files/{n}": n for n in names})


def tree(prefix):
    return [f for f in git("ls-tree", "-r", "--name-only", a.commit, prefix).decode().split("\n") if f]


rule("24_seed_runs_v8 (git ls-tree)", {"24_seed_runs_v8/" + f[len(E + "seed_runs_v8/"):]: f for f in tree(E + "seed_runs_v8/")})
rule("30_previous_rounds (git ls-tree)", {"30_previous_rounds/" + prev + "/" + f[len(E + prev + "/"):]: f for prev in ("seed_runs_v6", "seed_runs_v7") for f in tree(E + prev + "/")})
rule("29_isolation (git ls-tree)", {"29_isolation/" + f[len(E + "isolation/"):]: f for f in tree(E + "isolation/")})
rule("23_integration_pit2 (git ls-tree)", {"23_integration_pit2/" + f[len(E + "integration_pit2/"):]: f for f in tree(E + "integration_pit2/")})
CODE = ("requirements.lock", "Dockerfile", "ops/research_role.sql", "aqt/capability.py", "aqt/data/observed.py",
        "aqt/data/universe.py", "aqt/data/tradability.py", "aqt/research/fingerprint.py", "aqt/research/records.py",
        "tests/test_pit_provenance.py", "tests/test_research_role_sql.py", "tests/test_cli_entry_rules.py",
        "alembic/proposed/0005c_research_api.py", "tests/test_pit_cutoffs.py", "tests/test_pit_window.py",
        "tests/test_research_login_modes.py", "tests/test_privilege_check_script.py", "ops/privilege_check.py")
rule("27_code (fixed list of 18)", {f"27_code/{f}": f"backend/{f}" for f in CODE})
DOCS = {"ROOT_CAUSE_AND_REPRODUCIBILITY.md": "ROOT_CAUSE_AND_REPRODUCIBILITY.md", "THREAT_MODEL_AND_BOUNDARY.md": "THREAT_MODEL_AND_BOUNDARY.md",
        "SOURCE_OF_TRUTH.md": "SOURCE_OF_TRUTH.md", "PIT_INTEGRATION_PLAN.md": "PIT_INTEGRATION_PLAN.md",
        "INTEGRATION_PIT2.md": "INTEGRATION_PIT2.md", "DB_SIDE_INTERFACE_PROPOSAL.md": "DB_SIDE_INTERFACE_PROPOSAL.md", "INTEGRATION_CONFLICT_REVIEW.md": "INTEGRATION_CONFLICT_REVIEW.md",
        "03_RISK_ACCEPTANCE_NOTE.md": "RISK_ACCEPTANCE_NOTE.md", "04_TEST_SET_DIFF.md": "TEST_SET_DIFF.md",
        "05_FUTURE_SOLUTION_DESIGN.md": "FUTURE_SOLUTION_DESIGN.md", "06_DESIGN_AND_LIMITS.md": "DESIGN_AND_LIMITS.md",
        "07_institutional_20261102_evidence.json": "institutional_20261102_evidence.json",
        "08_institutional_20261102_field_changes.csv": "institutional_20261102_field_changes.csv",
        "09_read_only_evidence_script.py": "inst_evidence.py", "10_pit_test_output_full.txt": "pit_test_output_full.txt",
        "11_provenance_tests_output.txt": "PROVENANCE_TESTS_OUTPUT.txt", "12_role_and_cli_tests_output.txt": "ROLE_AND_CLI_TESTS_OUTPUT.txt", "13_ENTRY_COVERAGE_MATRIX.md": "ENTRY_COVERAGE_MATRIX.md",
        "15_runtime_refusal_log_PREVIOUS_COMMIT.txt": "runtime_refusal_log.txt",
        "16_runtime_refusal_script_PREVIOUS_COMMIT.py": "runtime_refusal_script.py",
        "29_lock_tamper_build_refused.txt": "lock_tamper_build_refused.txt", "30_lock_rebuild_identical.txt": "lock_rebuild_identical.txt",
        "28_verifier/verify_review_package.py": "verifier/verify_review_package.py"}
rule("top-level documents and evidence (fixed list)", {m: E + g for m, g in DOCS.items()})
rule("14_proposed_migration_0005b.py", {"14_proposed_migration_0005b.py": "backend/alembic/proposed/0005b_institutional_observations.py"})
rule("01 diff", {})
claimed_diff = "01_diff_main...claude-pit-institutional.diff"

found_by_rule = set(claimed) | generated | {claimed_diff}
missing = sorted(m for s in expected.values() for m in s if m not in data)
extra = sorted(m for m in data if m not in found_by_rule)
missing_other = [m for m in (generated | {claimed_diff}) if m not in data]
say("")
say("== files expected by each rule")
for name, s in expected.items():
    say(f"   {name}: expected {len(s)}, present {sum(1 for m in s if m in data)}")
check("no MISSING files (expected by a rule, absent from the zip)", not missing and not missing_other, f"missing={missing + missing_other}")
check("no EXTRA files (in the zip, claimed by no rule)", not extra, f"extra={extra}")
_stop_if_missing(missing + missing_other)
say(f"   generated members with no source to compare: {sorted(generated)} (listed, hashed, not blob-compared)")

# ---------------------------------------------------------------- blob comparison
say("")
say("== byte-for-byte comparison with the git blob at the commit")
ok_list, bad_list = [], []
for m in sorted(claimed):
    if m not in data:
        continue
    b = blob(claimed[m])
    (ok_list if b == data[m] else bad_list).append((m, claimed[m], blob_id(claimed[m]), msha[m]))
check(f"{len(ok_list)} members are byte-identical to their git blob", not bad_list, f"differing={[x[0] for x in bad_list]}")
d = git("diff", f"origin/main...{a.commit}")
check("01 diff equals a freshly generated `git diff origin/main...commit`", data.get(claimed_diff) == d, f"{len(d)} bytes")
with open(a.list, "w", encoding="utf-8", newline="\n") as fh:
    fh.write("# members of the zip that are byte-identical to a git blob at the commit (recomputed by verify_review_package.py)\n")
    fh.write("# member | git path | git blob id | sha256 of the member\n")
    for m, g, b, s in ok_list:
        fh.write(f"{m} | {g} | {b} | {s}\n")
    fh.write(f"# total: {len(ok_list)}\n")
say(f"   list written: {a.list} ({len(ok_list)} entries)")

# ---------------------------------------------------------------- SHA256SUMS inside the zip (only compared, never trusted)
say("")
say("== SHA256SUMS.txt inside the zip, compared with the recomputed hashes")
if "SHA256SUMS.txt" in data:
    s = dict(reversed(l.split("  ", 1)) for l in data["SHA256SUMS.txt"].decode().splitlines() if l)
    wrong = sorted(n for n in members if n != "SHA256SUMS.txt" and s.get(n) != msha[n])
    unlisted = sorted(set(members) - set(s) - {"SHA256SUMS.txt"})
    ghost = sorted(set(s) - set(members))
    check("SHA256SUMS.txt matches the recomputed hash of every member", not wrong and not unlisted and not ghost,
          f"wrong={wrong[:5]} unlisted={unlisted[:5]} not-in-zip={ghost[:5]}")

# ---------------------------------------------------------------- test outputs
say("")
say("== test outputs (five seeds, PIT and integration)")
SEEDS = ("unset", "0", "1", "15", "39")
res = {}
for tgt, want in (("pit", a.expect_pit), ("integ", a.expect_integ)):
    lists = {}
    for sd in SEEDS:
        name = f"24_seed_runs_v8/{tgt}/full_seed_{sd}.txt"
        t = data[name].decode("utf-8", "replace") if name in data else ""
        ls = t.splitlines()
        passed = sorted(re.sub(r"\s*\[\s*\d+%\]\s*$", "", l) for l in ls if " PASSED" in l)
        lists[sd] = passed
        m = re.search(r"(\d+) passed", ls[-1]) if ls else None
        bad = [l for l in ls if re.search(r" (FAILED|ERROR|SKIPPED|XFAIL|XPASS)\b", l)]
        check(f"{tgt} seed={sd}: summary line, no FAILED/ERROR/SKIPPED lines", bool(m) and int(m.group(1)) == want and not bad,
              f"summary={ls[-1].strip('= ')[:60] if ls else 'missing'} PASSED-lines={len(passed)} bad={len(bad)}")
    check(f"{tgt}: the five seeds ran the same {want} tests", all(v == lists['unset'] for v in lists.values()))
    res[tgt] = set(lists["unset"])
check("every PIT test is also in the integration run (PIT minus integration is empty)", not (res["pit"] - res["integ"]),
      f"pit-only={len(res['pit'] - res['integ'])} integration-only={len(res['integ'] - res['pit'])}")
check("the stored 10_ output equals seed=unset PIT output", data.get("10_pit_test_output_full.txt") == data.get("24_seed_runs_v8/pit/full_seed_unset.txt"))

# ---------------------------------------------------------------- the proposed research role, re-read from the zip
say("")
say("== proposed research role (27_code/ops/research_role.sql inside the zip)")
role = re.sub(r"--[^\n]*", "", data["27_code/ops/research_role.sql"].decode("utf-8"))
FIVE = ("institutional_trades", "margin_trades", "valuations", "raw_payloads", "data_quality_issues")
grants = [st for st in role.split(";") if re.match(r"\s*GRANT\b", st, re.I) and re.search(r"\bTO\s+aqt_research\b", st, re.I)]
check("the role SQL has GRANT statements to aqt_research (the check is not vacuous)", len(grants) >= 3, f"{len(grants)} grants")
check("none of the five restricted or derived tables appears in any GRANT to aqt_research", not [g for g in grants if any(t in g for t in FIVE)],
      f"offending={[g.strip()[:60] for g in grants if any(t in g for t in FIVE)]}")
check("no blanket 'ALL TABLES' grant", not [g for g in grants if re.search(r"ALL\s+TABLES", g, re.I)])

# ---------------------------------------------------------------- the integration worktree
say("")
say("== temporary integration worktree")
W = a.integ
head = git("rev-parse", "HEAD", cwd=W).decode().strip()
# time-point fix: the package names the integration commit it was built against; that commit must EXIST, be the one the package describes (the
# structural checks below run on IT, not on today's HEAD) and still be part of the integration history. Today's HEAD may have moved on.
ih = git("rev-parse", "--verify", a.integ_head + "^{commit}", cwd=W).decode().strip()
check(f"the integration commit named by the package ({a.integ_head[:12]}) exists in the integration repository", ih == a.integ_head, ih)
check("... and is HEAD or an ancestor of the current integration HEAD (history was not rewritten)", subprocess.run([a.git, "--no-optional-locks", "merge-base", "--is-ancestor", a.integ_head, head], cwd=W).returncode == 0, f"current HEAD {head[:12]}")
check("integration worktree is clean (tracked and untracked, ignored files excluded)", git("status", "--short", cwd=W).strip() == b"")
check("integration branch is tmp/integ-pit2", git("branch", "--show-current", cwd=W).decode().strip() == "tmp/integ-pit2")
parents = lambda c: git("log", "-1", "--format=%P", c, cwd=W).decode().split()  # noqa: E731
chain = [("85f9457", "972d9e7"), ("60e73f4ba243a8bbcfb223590fb7c81cc071d1af", None)]
p3 = parents("60e73f4ba243a8bbcfb223590fb7c81cc071d1af")
p4 = parents("db3b1ef9f29a935056cb8870a806cc00ae0147e5")
check("step 3 merge parents are PR #9 85f9457 and PIT b2f7b91", [x[:7] for x in p3] == ["85f9457", "b2f7b91"], str([x[:7] for x in p3]))
check("step 4 merge parents are step 3 and PR #8 5c894ae", [x[:7] for x in p4] == ["60e73f4", "5c894ae"], str([x[:7] for x in p4]))
check("fix-up commit 4d11b6e has parent db3b1ef", [x[:7] for x in parents("4d11b6e")] == ["db3b1ef"])
check("step 5 merge 1456b7b has parents 4d11b6e and PIT 79860d3", [x[:7] for x in parents("1456b7b")] == ["4d11b6e", "79860d3"], str([x[:7] for x in parents("1456b7b")]))
check("fix-up 2 commit 939c3be has parent 1456b7b", [x[:7] for x in parents("939c3be")] == ["1456b7b"])
S6 = "8055ad6fee71383dc14a8e3c8e7054010f3e83ff"
check("step 6 merge 8055ad6 has parents 939c3be and PIT 9a086b3", [x[:7] for x in parents(S6)] == ["939c3be", "9a086b3"], str([x[:7] for x in parents(S6)]))
check("fix-up 3 847a445 has parent 8055ad6", [x[:7] for x in parents("847a445")] == ["8055ad6"])
S7 = "c59d3ee208309cdb8fce33943e8415eb7cf416af"
check("step 7 merge c59d3ee has parents 847a445 and PIT 28d7658", [x[:7] for x in parents(S7)] == ["847a445", "28d7658"], str([x[:7] for x in parents(S7)]))
check("fix-up 4 067a3e6 has parent c59d3ee", [x[:7] for x in parents("067a3e6")] == ["c59d3ee"])
check("step 8 merge (the integration HEAD) has parents 067a3e6 and PIT 96f0c06", [x[:7] for x in parents(a.integ_head)] == ["067a3e6", "96f0c06"], str([x[:7] for x in parents(a.integ_head)]))
check("PR #9 contains PR #7 (fast-forward order is real)", subprocess.run([a.git, "--no-optional-locks", "merge-base", "--is-ancestor", "972d9e7", "85f9457"], cwd=W).returncode == 0)
check("merge-base of both steps is main cbd07ba", all(git("merge-base", x, y, cwd=W).decode().strip().startswith("cbd07ba") for x, y in (("85f9457", "b2f7b91"), ("60e73f4", "5c894ae"))))

patch_regen = git("diff", "db3b1ef9f29a935056cb8870a806cc00ae0147e5", "4d11b6e6fd1818156fef1532ec6b3166dada0387", cwd=W)
stored = data.get("23_integration_pit2/integ_pit2_fixups.patch", b"")
check("fix-up patch regenerated from git equals the stored patch (after CRLF/BOM normalisation)", norm(patch_regen) == norm(stored),
      f"regenerated sha256={sha(patch_regen)} stored(as-is)={sha(stored)} stored(normalised)={sha(norm(stored))}")
check("stored patch file SHA-256 is 9c83bcc7a1a4663a0049cc57f932113641e9b4e2759c7c24b53f84de199a3324",
      sha(stored) == "9c83bcc7a1a4663a0049cc57f932113641e9b4e2759c7c24b53f84de199a3324")
patch2 = git("diff", "1456b7bcdb0efd64ab759efc164285b8d492c892", "939c3be00561311f8fae489db8a13afad70ee93e", cwd=W)
stored2 = data.get("23_integration_pit2/integ_pit2_fixup2.patch", b"")
check("fix-up 2 patch regenerated from git equals the stored patch (after CRLF/BOM normalisation)", norm(patch2) == norm(stored2),
      f"regenerated sha256={sha(patch2)} stored(as-is)={sha(stored2)}")
patch3 = git("diff", S6, "847a4457798541acfa3126255f3ba088c805075a", cwd=W)
stored3 = data.get("23_integration_pit2/integ_pit2_fixup3.patch", b"")
check("fix-up 3 patch regenerated from git equals the stored patch (after CRLF/BOM normalisation)", norm(patch3) == norm(stored3), f"regenerated sha256={sha(patch3)} stored(as-is)={sha(stored3)}")
patch4 = git("diff", S7, "067a3e6c11c4dc0c4489720be803c92226c9ba44", cwd=W)
stored4 = data.get("23_integration_pit2/integ_pit2_fixup4.patch", b"")
check("fix-up 4 patch regenerated from git equals the stored patch (after CRLF/BOM normalisation)", norm(patch4) == norm(stored4), f"regenerated sha256={sha(patch4)} stored(as-is)={sha(stored4)}")
tst = git("show", f"{a.integ_head}:backend/tests/test_integration_cli_entries.py", cwd=W)
check("the integration CLI entry test file in the zip equals the one in the integration worktree", norm(tst) == norm(data.get("23_integration_pit2/test_integration_cli_entries.py", b"")))
for step, cm in (("step3_PIT", "60e73f4ba243a8bbcfb223590fb7c81cc071d1af"), ("step4_PR8", "db3b1ef9f29a935056cb8870a806cc00ae0147e5"),
                 ("step5_PIT2", "1456b7bcdb0efd64ab759efc164285b8d492c892"), ("step6_PIT3", S6),
                 ("step7_PIT4", S7)):
    regen = git("show", "--format=%H %s", "--cc", cm, cwd=W)
    st = data.get(f"23_integration_pit2/conflict_resolution_{step}.diff", b"")
    check(f"conflict resolution {step} regenerated from `git show --cc` equals the stored copy", norm(regen).strip() == norm(st).strip(),
          f"regenerated={sha(norm(regen).strip())[:16]} stored={sha(norm(st).strip())[:16]}")

say("")
say("== 'unchanged versus the PR' claims (recomputed in the integration worktree)")


def same(base, path):
    return subprocess.run([a.git, "--no-optional-locks", "diff", "--quiet", base, a.integ_head, "--", path], cwd=W).returncode == 0


check("scripts/ is identical to PR #7 972d9e7", same("972d9e7", "scripts"))
check("0005a_job_reconciliations.py is identical to PR #9 85f9457", same("85f9457", "backend/alembic/versions/0005a_job_reconciliations.py"))
ns = git("diff", "--numstat", "85f9457", a.integ_head, "--", "backend/aqt/data/reconcile.py", cwd=W).decode().split()
check("reconcile.py differs from PR #9 by exactly 4 added, 0 removed lines", ns[:2] == ["4", "0"], str(ns[:3]))
ns = git("diff", "--numstat", "5c894ae", a.integ_head, "--", "backend/aqt/research/factors.py", cwd=W).decode().split()
check("factors.py differs from PR #8 by exactly 2 added, 0 removed lines", ns[:2] == ["2", "0"], str(ns[:3]))
for f in ("regimes.py", "registry.py", "promotion.py", "research_run.py"):
    check(f"research/{f} is identical to PR #8 5c894ae", same("5c894ae", f"backend/aqt/research/{f}"))
rv = git("show", f"{a.integ_head}:backend/alembic/versions/0006_factor_studies.py", cwd=W).decode()
check("0006 now follows 0005a", 'down_revision = "0005a"' in rv and "Revises: 0005a" in rv)

say("")
say("== previous integration worktree (must be untouched)")
OW = a.old_integ
check("E:/aqt-integ HEAD is d602d11dcbb431eeb28861d82169e741a7830140", git("rev-parse", "HEAD", cwd=OW).decode().strip() == "d602d11dcbb431eeb28861d82169e741a7830140")
st = [l for l in git("status", "--short", cwd=OW).decode().split("\n") if l.strip()]
check("E:/aqt-integ still has exactly its 10 uncommitted modifications (and nothing else)", len(st) == 10 and all(l.startswith(" M") for l in st), f"{len(st)} entries")
say("   read-only: git status/diff/rev-parse/show/ls-tree/log/merge-base only")

say("")
say("== privilege evidence (29_isolation/privilege_check_output.txt inside the zip, re-read independently)")
pc = data.get("29_isolation/privilege_check_output.txt", b"").decode("utf-8", "replace")
check("the privilege check output exists, ends with ALL CHECKS PASSED, has no FAIL line", bool(pc) and re.search(r"SUMMARY: ALL \d+ CHECKS PASSED", pc) is not None and "[FAIL]" not in pc)
for t in ("institutional_trades", "margin_trades", "valuations", "raw_payloads", "data_quality_issues"):
    m = re.search(rf"^\s+{t}\s+SELECT=(\w) INSERT=(\w) UPDATE=(\w) DELETE=(\w) TRUNCATE=(\w) REFERENCES=(\w) TRIGGER=(\w)\s*$", pc, re.M)
    check(f"{t}: every privilege of aqt_research is `f` in the output", bool(m) and set(m.groups()) == {"f"}, str(m.groups() if m else "line missing"))
    check(f"{t}: SELECT and INSERT really got `permission denied`", all(re.search(rf"{v}\s+{t}\s+rc=1 -> ERROR:\s+permission denied for table {t}", pc) for v in ("SELECT", "INSERT")))
check("the output says it does NOT establish C3 and that nothing was applied to a real database", "does NOT establish C3" in pc and "Nothing is applied to any real database" in pc)
check("the output shows the project removed with no container, volume or network left", len(re.findall(r"\[PASS\] no (containers|volumes|networks) of the project are left", pc)) == 3)
env = data.get("02_changed_files/.env.example", b"").decode("utf-8", "replace")
check(".env.example (a changed file in the zip) documents AQT_RESEARCH_REQUIRE_LOGIN and says application layer only / C3", "AQT_RESEARCH_REQUIRE_LOGIN" in env and "application layer only" in env and "C3" in env)
say("")
say("== isolation of the test runs (recomputed from the matrix logs inside the zip)")
logs = {t: data.get(f"24_seed_runs_v8/seed_matrix_{t}.txt", b"").decode("utf-8", "replace") for t in ("pit", "integ")}
seen_projects, seen_ids = [], []
for t, lg in logs.items():
    started = re.findall(r"project=(aqtiso-\S+) start", lg)
    conts = re.findall(r"container=(\S+) id=(\S+) created", lg)
    projects = [c[0][:-len("-testdb-1")] for c in conts]  # a run counts when it produced a database container and an exit line
    interrupted = sorted(set(started) - set(projects))
    if interrupted:
        say(f"   {t}: interrupted attempts (started, never completed, cleaned up and rerun; listed, not counted): {interrupted}")
    exits = re.findall(r"exit=(\d+) containers_left_after_down=(\d+)", lg)
    check(f"{t}: five completed runs, five different compose projects named aqtiso-{t}-<seed>", len(projects) == 5 and len(set(projects)) == 5 and all(x.startswith(f"aqtiso-{t}-") for x in projects), str(projects))
    check(f"{t}: five different database containers, each named after its own project", len(conts) == 5 and len({c[0] for c in conts}) == 5 and len({c[1] for c in conts}) == 5
          and all(c[0].endswith("-testdb-1") and c[0].startswith("aqtiso-") for c in conts), str([c[0] for c in conts]))
    check(f"{t}: every run exited 0 and left no container behind after `down`", len(exits) == 5 and all(e == ("0", "0") for e in exits), str(exits))
    seen_projects += projects
    seen_ids += [c[1] for c in conts]
check("PIT and integration did not share a project or a database container", len(set(seen_projects)) == 10 and len(set(seen_ids)) == 10)
check("no run used the shared production-named test database aqt-testdb-1 or the project `aqt`", "aqt-testdb-1" not in logs["pit"] + logs["integ"] and not re.search(r"project=aqt\b", logs["pit"] + logs["integ"]))
check("the two targets used two different image tags", len(set(re.findall(r"image=(\S+)", logs["pit"] + logs["integ"]))) == 2)
say("")
say("== production containers (read-only `docker inspect`, compared with the snapshot taken before the isolated runs)")
def inspect_prod():
    r = subprocess.run(["docker", "inspect", "aqt-db-1", "aqt-api-1", "aqt-scheduler-1", "--format",
                        "{{.Name}} id={{.Id}} started_at={{.State.StartedAt}} restart_count={{.RestartCount}} image={{.Image}} status={{.State.Status}}"],
                       capture_output=True)
    return [l for l in r.stdout.decode().splitlines() if l.strip()], r.returncode
now, rc = inspect_prod()
before = [l for l in open(a.prod_before, encoding="utf-8-sig").read().splitlines() if l.startswith("/aqt-")]
check("docker inspect of the three production containers succeeded", rc == 0 and len(now) == 3, f"rc={rc}")
check("id, started_at, restart_count, image and status of aqt-db-1, aqt-api-1, aqt-scheduler-1 are identical to the snapshot taken before the runs",
      sorted(now) == sorted(before), f"before={len(before)} now={len(now)}")
say("   read-only: docker inspect only")

say("")
say(f"SUMMARY: {'ALL CHECKS PASSED' if not fails else str(len(fails)) + ' CHECK(S) FAILED'}")
for f in fails:
    say(f"   FAILED: {f}")
text = "\n".join(lines) + "\n"
open(a.out, "w", encoding="utf-8", newline="\n").write(text)
sys.stdout.buffer.write(text.encode("utf-8"))
sys.exit(1 if fails else 0)
