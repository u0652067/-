"""Independent, read-only verifier for a PR source review package (PR #7 / #8 / #9).

Trusts nothing inside the zip except as a claim to be recomputed. From the repository it recomputes: that head and review base exist, the base is an
ancestor of the head, the review base kind (PR #9: the PR #7 head, which must be an ancestor of the PR #9 head), the full diff SHA-256, the `git archive`
SHA-256, the commit list, the changed-file list with blob ids, every packaged file against the git blob at the head, the member list (SHA256SUMS.txt,
MISSING and EXTRA members), the test output (re-read; the summary line must equal the claim), and that this verifier is the one packaged.
Every condition under which it cannot verify is a readable [FAIL] line and exit code 1 (internal errors: exit code 2). A pass requires exit code 0 and
the line "SUMMARY: ALL CHECKS PASSED".

python -I -B verify_source_package.py --zip PR7_source_review.zip --repo <repo> --out <file> [--git git] [--online]
"""
import argparse
import hashlib
import io
import json
import re
import subprocess
import sys
import zipfile


class Fatal(Exception):
    """Verification cannot be completed: readable failure, exit code 1."""


_STATE = {"out": None, "lines": None}
KNOWN_SCHEMAS = ("aqt.source_review_package/1",)


def _die(tp, e, tb):
    fatal = tp is Fatal
    msg = str(e) if fatal else f"internal error ({tp.__name__}: {e}); verification was NOT completed - this is NOT a pass"
    ls = _STATE["lines"] if _STATE["lines"] is not None else []
    ls += [f"[FAIL] {msg}", "", f"SUMMARY: VERIFICATION INCOMPLETE - {msg}"]
    text = "\n".join(ls) + "\n"
    if _STATE["out"]:
        try:
            open(_STATE["out"], "w", encoding="utf-8", newline="\n").write(text)
        except OSError:
            pass
    sys.stdout.buffer.write(text.encode("utf-8", "replace"))
    sys.exit(1 if fatal else 2)


sys.excepthook = _die
p = argparse.ArgumentParser()
p.add_argument("--zip", required=True)
p.add_argument("--repo", required=True)
p.add_argument("--out", required=True)
p.add_argument("--git", default="git")
p.add_argument("--online", action="store_true", help="also ask the remote (git ls-remote) for refs/pull/N/head")
a = p.parse_args()
_STATE["out"] = a.out
lines, fails = [], []
_STATE["lines"] = lines


def say(s=""):
    lines.append(s)


def check(name, ok, detail=""):
    say(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  -- {detail}" if detail else ""))
    if not ok:
        fails.append(name)
    return ok


def git(*args):
    try:
        r = subprocess.run([a.git, "--no-optional-locks", "-c", "core.autocrlf=false", *args], cwd=a.repo, capture_output=True)
    except OSError as e:
        raise Fatal(f"cannot run git ({e})")
    if r.returncode != 0:
        raise Fatal(f"git {' '.join(args)} failed: {r.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return r.stdout


def sha(b):
    return hashlib.sha256(b).hexdigest()


try:
    zb = open(a.zip, "rb").read()
except OSError as e:
    raise Fatal(f"cannot read the package: {e}")
say("PR source review package verifier (independent, read-only)")
say(f"zip SHA-256 : {sha(zb)}   size {len(zb)}")
try:
    zf = zipfile.ZipFile(io.BytesIO(zb))
except zipfile.BadZipFile as e:
    raise Fatal(f"the package is not a readable zip file: {e}")
check("zip CRC", zf.testzip() is None)
names = [n for n in zf.namelist() if not n.endswith("/")]
check("no duplicate member names", len(names) == len(set(names)), f"{len(names)} members")
data = {n: zf.read(n) for n in names}
if "SHA256SUMS.txt" not in data:
    raise Fatal("the package has no SHA256SUMS.txt member list: it cannot be verified (a CRC check alone is not verification)")
if "PACKAGE_MANIFEST.json" not in data:
    raise Fatal("the package has no PACKAGE_MANIFEST.json: it does not say what it claims to be")
try:
    m = json.loads(data["PACKAGE_MANIFEST.json"])
except ValueError as e:
    raise Fatal(f"PACKAGE_MANIFEST.json is not valid JSON ({e})")
if m.get("schema") not in KNOWN_SCHEMAS:
    raise Fatal(f"unknown package schema {m.get('schema')!r}")
for k in ("pr_number", "remote_head", "review_base", "diff_sha256", "git_archive_sha256", "commits", "changed_files", "tests", "branch"):
    if k not in m:
        raise Fatal(f"PACKAGE_MANIFEST.json has no {k!r}")
head, base, n = m["remote_head"], m["review_base"], m["pr_number"]
say(f"claim       : PR #{n}  head {head}  review base {base}")
# commits must exist (a claimed commit that does not exist is a failure, not a crash)
for label, c in (("remote head", head), ("review base", base)):
    got = git("rev-parse", "--verify", c + "^{commit}").decode().strip()
    check(f"the {label} commit exists in the repository", got == c, got[:12])
sums = {}
for l in data["SHA256SUMS.txt"].decode().splitlines():
    if l.strip():
        if "  " not in l:
            raise Fatal(f"SHA256SUMS.txt has a malformed line: {l[:60]!r}")
        h, f = l.split("  ", 1)
        sums[f] = h
bad = [f for f in names if f != "SHA256SUMS.txt" and sums.get(f) != sha(data[f])]
check("SHA256SUMS.txt equals the recomputed hash of every member", not bad and set(sums) == set(names) - {"SHA256SUMS.txt"}, str(bad[:4]))

# ---------------------------------------------------------------- expected members from the repository (not from the zip)
changed = git("diff", "--name-status", "--no-renames", base, head).decode().splitlines()
real = {l.split("\t", 1)[1]: l.split("\t", 1)[0] for l in changed}
claimed = {r["path"]: r["status"] for r in m["changed_files"]}
check("the changed-file list equals `git diff --name-status` recomputed here", claimed == real, f"{len(real)} files")
expected = {"PACKAGE_MANIFEST.json", "SHA256SUMS.txt", "README.md", "diff_vs_review_base.patch", "tests/pytest_output.txt", "tests/COMMAND.txt", "verifier/verify_source_package.py"}
expected |= {"files/" + p for p, s in real.items() if s != "D"}
if m.get("review_base_is_pr7_head"):
    expected.add("diff_vs_main.patch")
missing = sorted(expected - set(names))
extra = sorted(set(names) - expected)
check("no MISSING members (the repository says they belong, the zip lacks them)", not missing, str(missing[:6]))
check("no EXTRA members (in the zip, belonging to nothing)", not extra, str(extra[:6]))
if missing:
    raise Fatal(f"{len(missing)} member(s) the package must contain are absent ({', '.join(missing[:5])}...); the remaining checks need them")

# ---------------------------------------------------------------- recomputation
check("review base is an ancestor of the head", subprocess.run([a.git, "merge-base", "--is-ancestor", base, head], cwd=a.repo).returncode == 0)
main = git("rev-parse", "origin/main").decode().strip()
if n == 9:
    pr7 = git("rev-parse", "origin/claude/deploy-safety").decode().strip()
    check("PR #9: the review base is the PR #7 head, NOT main (the PR #7 changes are not part of this review)", base == pr7 and base != main and m.get("review_base_is_pr7_head") is True, f"base {base[:7]}")
    check("PR #9 contains PR #7 (the PR #7 head is an ancestor of the PR #9 head)", subprocess.run([a.git, "merge-base", "--is-ancestor", pr7, head], cwd=a.repo).returncode == 0)
    ctx = git("diff", "--binary", main, head)
    check("the context diff against main is recomputed and equal, and is declared context only",
          ctx == data["diff_vs_main.patch"] and m["context_diff_vs_main"]["sha256"] == sha(ctx) and "context only" in m["context_diff_vs_main"]["note"])
else:
    check(f"PR #{n}: the review base is origin/main", base == main, f"base {base[:7]}")
diff = git("diff", "--binary", base, head)
check("the full diff SHA-256 is recomputed from git and equals the claim", sha(diff) == m["diff_sha256"] and len(diff) == m["diff_bytes"], sha(diff)[:16])
check("the packaged diff file equals the recomputed diff byte for byte", data["diff_vs_review_base.patch"] == diff)
check("the diff command stated in the manifest is the one used", m["diff_command"] == f"git diff --binary {base} {head}")
tar = git("archive", "--format=tar", head)
check("the `git archive` of the head (a clean export) has the claimed SHA-256", sha(tar) == m["git_archive_sha256"] and len(tar) == m["git_archive_bytes"], sha(tar)[:16])
commits = [{"commit": l.split(" ", 1)[0], "subject": l.split(" ", 1)[1]} for l in git("log", "--reverse", "--format=%H %s", f"{base}..{head}").decode().splitlines()]
check("the commit list equals `git log base..head` recomputed here", commits == m["commits"], f"{len(commits)} commits")
check("the head's tree id equals the claim", git("rev-parse", f"{head}^{{tree}}").decode().strip() == m["tree"])
files_ok = True
for r in m["changed_files"]:
    if r["status"] == "D":
        continue
    blob = git("show", f"{head}:{r['path']}")
    files_ok &= data.get("files/" + r["path"]) == blob and r["sha256"] == sha(blob) and r["blob_id"] == git("rev-parse", f"{head}:{r['path']}").decode().strip()
check(f"every packaged file is byte-identical to the git blob at the head ({sum(1 for r in m['changed_files'] if r['status'] != 'D')} files), with matching blob ids and hashes", files_ok)
local = {l.split()[1]: l.split()[0] for l in git("for-each-ref", "--format=%(objectname) %(refname)", "refs/remotes/origin").decode().splitlines()}
check("the remote-tracking branch of the PR points at the claimed head", local.get("refs/remotes/origin/" + m["branch"]) == head, m["branch"])
if a.online:
    rem = {l.split()[1]: l.split()[0] for l in git("ls-remote", "origin", f"refs/pull/{n}/head").decode().splitlines()}
    check(f"the remote itself reports refs/pull/{n}/head = the claimed head", rem.get(f"refs/pull/{n}/head") == head)
else:
    say(f"[INFO] remote not asked (use --online): refs/pull/{n}/head is checked through the local remote-tracking ref only")

# ---------------------------------------------------------------- tests, verifier, claims
t = m["tests"]
raw = data["tests/pytest_output.txt"].decode("utf-8", "replace")
check("the test output hash equals the claim", sha(raw.encode("utf-8")) == t["raw_output_sha256"])
summ = [l for l in raw.splitlines() if re.search(r"\d+ passed", l)]
check("the raw test output ends with a pass summary equal to the claim, and has no failed / error / skipped count",
      bool(summ) and summ[-1].strip("= ") == t["result"] and not re.search(r"\b\d+ (failed|error|errors|skipped)\b", summ[-1]), t["result"])
check("the test command stated in the manifest is the one packaged", data["tests/COMMAND.txt"].decode().strip() == t["command"])
readme = (f"# {m['title']} - source review package\n\nRemote head `{head}` (`refs/pull/{n}/head`), review base `{base}` = {m['review_base_kind']}.\n"
          f"Diff SHA-256 `{m['diff_sha256']}` (`{m['diff_command']}`).\n\nIndependent verification (read-only):\n"
          "`python -I -B verifier/verify_source_package.py --zip <this zip> --repo <repository> --out <file>`\n\n"
          "Historical material (earlier review zips) is kept unchanged and is not replaced by this package.\n")
check("README.md is exactly the text regenerated from the (recomputed) manifest values", data["README.md"].decode("utf-8") == readme)
try:
    me = open(__file__, "rb").read()
except OSError:
    me = None
check("this verifier is the one packaged (byte-identical)", me == data["verifier/verify_source_package.py"])
check("the manifest disclaims merge / push / migration / deployment", any("no merge, push, migration or deployment" in x for x in m.get("not_claimed", [])))
say("")
say(f"SUMMARY: {'ALL CHECKS PASSED' if not fails else str(len(fails)) + ' CHECK(S) FAILED'}")
for f in fails:
    say(f"   FAILED: {f}")
text = "\n".join(lines) + "\n"
open(a.out, "w", encoding="utf-8", newline="\n").write(text)
sys.stdout.buffer.write(text.encode("utf-8"))
sys.exit(1 if fails else 0)
