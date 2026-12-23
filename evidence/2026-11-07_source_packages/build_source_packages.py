"""Build the PR #7 / #8 / #9 source review packages from clean `git archive` exports (read-only against the repository; writes only the zips and a copy of each manifest).

  python build_source_packages.py --repo E:\\自我成長股票分析 --tests evidence/2026-11-07_release_review/unit_tests --out data/reports --notes <dir for manifest copies>

Each package:  PACKAGE_MANIFEST.json (exact remote head, review base, base kind, commit list, diff command + SHA-256 + size, git-archive SHA-256, changed-file list with blob ids),
diff_vs_review_base.patch (+ diff_vs_main.patch for PR #9, whose review base is the PR #7 head, never main), files/<changed files at head>, tests/ (command, raw output),
SHA256SUMS.txt (every other member), README.md, verifier/verify_source_package.py (the independent verifier, byte-identical to the one in git at build time).
Existing zips are never overwritten.
"""
import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import zipfile

p = argparse.ArgumentParser()
p.add_argument("--repo", required=True)
p.add_argument("--tests", required=True)
p.add_argument("--out", required=True)
p.add_argument("--notes", required=True)
p.add_argument("--git", default="git")
p.add_argument("--replace-draft", action="store_true", help="replace a *_source_review.zip built earlier in the same session (never any other file)")
a = p.parse_args()
HERE = os.path.dirname(os.path.abspath(__file__))
VERIFIER = os.path.join(HERE, "verifier", "verify_source_package.py")


def git(*args, ok=(0,)):
    r = subprocess.run([a.git, "--no-optional-locks", "-c", "core.autocrlf=false", *args], cwd=a.repo, capture_output=True)
    if r.returncode not in ok:
        raise SystemExit(f"git {' '.join(args)} failed: {r.stderr.decode('utf-8', 'replace')[:200]}")
    return r.stdout


def sha(b):
    return hashlib.sha256(b).hexdigest()


MAIN = git("rev-parse", "origin/main").decode().strip()
H7, H8, H9 = (git("rev-parse", x).decode().strip() for x in ("7c1a2db", "5c894ae", "c5045f6"))
remote = {l.split()[1]: l.split()[0] for l in git("ls-remote", "origin", "refs/pull/*/head").decode().splitlines()}
assert (remote["refs/pull/7/head"], remote["refs/pull/8/head"], remote["refs/pull/9/head"]) == (H7, H8, H9), remote
UNITS = [
    dict(n=7, key="pr7", title="PR #7 deployment safety", head=H7, base=MAIN, base_kind="origin/main (PR #7 is based directly on main)", branch="claude/deploy-safety", extra_base=None),
    dict(n=8, key="pr8", title="PR #8 research layer (factor / score studies, 0006)", head=H8, base=MAIN, base_kind="origin/main (PR #8 is based directly on main)", branch="claude/phase2-research", extra_base=None),
    dict(n=9, key="pr9", title="PR #9 append-only reconciliation (0005a)", head=H9, base=H7, base_kind="the PR #7 head (this branch merges claude/deploy-safety: the PR #7 changes are NOT part of this review; the diff against main is included only as context)", branch="claude/job-reconciliation", extra_base=MAIN),
]
os.makedirs(a.out, exist_ok=True)
os.makedirs(a.notes, exist_ok=True)
VER = open(VERIFIER, "rb").read()
for u in UNITS:
    head, base = u["head"], u["base"]
    assert subprocess.run([a.git, "merge-base", "--is-ancestor", base, head], cwd=a.repo).returncode == 0
    diff = git("diff", "--binary", base, head)
    commits = [{"commit": l.split(" ", 1)[0], "subject": l.split(" ", 1)[1]} for l in git("log", "--reverse", "--format=%H %s", f"{base}..{head}").decode().splitlines()]
    changed = []
    for l in git("diff", "--name-status", "--no-renames", base, head).decode().splitlines():
        st, path = l.split("\t", 1)
        row = {"status": st, "path": path}
        if st != "D":
            b = git("show", f"{head}:{path}")
            row |= {"blob_id": git("rev-parse", f"{head}:{path}").decode().strip(), "sha256": sha(b), "bytes": len(b)}
        changed.append(row)
    tar = git("archive", "--format=tar", head)
    raw = open(os.path.join(a.tests, f"{u['key']}_pytest.txt"), encoding="utf-8", errors="replace").read()
    summary = [l for l in raw.splitlines() if re.search(r"\d+ passed", l)][-1].strip("= ")
    m = {"schema": "aqt.source_review_package/1", "pr_number": u["n"], "title": u["title"], "branch": u["branch"], "remote_ref": f"refs/pull/{u['n']}/head",
         "remote_head": head, "tree": git("rev-parse", f"{head}^{{tree}}").decode().strip(),
         "review_base": base, "review_base_kind": u["base_kind"], "origin_main": MAIN,
         "diff_command": f"git diff --binary {base} {head}", "diff_sha256": sha(diff), "diff_bytes": len(diff),
         "git_archive_command": f"git archive --format=tar {head}", "git_archive_sha256": sha(tar), "git_archive_bytes": len(tar),
         "commits": commits, "changed_files": changed,
         "tests": {"command": f"docker compose -p aqtiso-rel-{u['key']} --profile test run --rm -T --build test python -m pytest -q --no-header -p no:cacheprovider",
                   "environment": "clean `git archive` export of the head, empty .env, own compose project and own PostgreSQL container (removed afterwards), seed unset, single run",
                   "result": summary, "raw_output_member": "tests/pytest_output.txt", "raw_output_sha256": sha(raw.encode("utf-8"))},
         "not_claimed": ["no merge, push, migration or deployment is implied", "the result is for this head only; it says nothing about the integration tree",
                         "local branch commits that are NOT in the remote head are not part of this package"]}
    members = {"diff_vs_review_base.patch": diff, "tests/pytest_output.txt": raw.encode("utf-8"),
               "tests/COMMAND.txt": (m["tests"]["command"] + "\n").encode(), "verifier/verify_source_package.py": VER}
    if u["extra_base"]:
        members["diff_vs_main.patch"] = git("diff", "--binary", u["extra_base"], head)
        m["context_diff_vs_main"] = {"command": f"git diff --binary {u['extra_base']} {head}", "sha256": sha(members["diff_vs_main.patch"]), "bytes": len(members["diff_vs_main.patch"]),
                                     "note": "includes the PR #7 changes; context only"}
        m["review_base_is_pr7_head"] = True
        m["contains_pr7"] = True
    for r in changed:
        if r["status"] != "D":
            members["files/" + r["path"]] = git("show", f"{head}:{r['path']}")
    members["README.md"] = (f"# {u['title']} - source review package\n\nRemote head `{head}` (`refs/pull/{u['n']}/head`), review base `{base}` = {u['base_kind']}.\n"
                            f"Diff SHA-256 `{m['diff_sha256']}` (`{m['diff_command']}`).\n\nIndependent verification (read-only):\n"
                            f"`python -I -B verifier/verify_source_package.py --zip <this zip> --repo <repository> --out <file>`\n\n"
                            "Historical material (earlier review zips) is kept unchanged and is not replaced by this package.\n").encode()
    members["PACKAGE_MANIFEST.json"] = (json.dumps(m, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode()
    sums = "\n".join(f"{sha(b)}  {k}" for k, b in sorted(members.items())) + "\n"
    members["SHA256SUMS.txt"] = sums.encode()
    z = os.path.join(a.out, f"PR{u['n']}_source_review.zip")
    if os.path.exists(z) and not (a.replace_draft and z.endswith("_source_review.zip")):
        raise SystemExit(f"refusing to overwrite {z}")
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for k in sorted(members):
            zf.writestr(zipfile.ZipInfo(k, (2026, 11, 7, 0, 0, 0)), members[k], zipfile.ZIP_DEFLATED)
    open(os.path.join(a.notes, f"PR{u['n']}_PACKAGE_MANIFEST.json"), "wb").write(members["PACKAGE_MANIFEST.json"])
    print(f"PR{u['n']}", os.path.basename(z), sha(open(z, 'rb').read()), "members", len(members), "diff", m["diff_sha256"][:16], "base", base[:7], "head", head[:7])
