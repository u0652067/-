"""Regression tests for the VERIFIERS themselves (stdlib unittest; changes nothing in the repository, works on copies in a FRESH temporary directory).

For every verifier and its package it checks that
  * the untouched copy passes (exit 0, "ALL CHECKS PASSED")
  * each of these defects is rejected with a NON-ZERO exit code and a READABLE message, never a traceback, never "only the CRC":
      content_diff   one member changed by one space, SHA256SUMS.txt rewritten to agree (the zip's own list cannot be what catches it)
      no_sums        SHA256SUMS.txt removed
      extra_file     a member the package should not contain (list rewritten)
      missing_file   a member the package must contain removed (list rewritten)
      bad_json       a JSON member corrupted (list rewritten)
      unknown_tool   a stored evidence file claims a tool version nobody knows (list rewritten)   [verifiers that read such a file]
      bad_commit     the expected commit does not exist
      not_a_zip      the file is not a zip at all
usage: python -I -B verifier_regression.py --repo <repo> --out <summary.json> [--git git] [--only NAME[,NAME]]
Exit code 0 only if every case behaved as required.
"""
import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import zipfile

p = argparse.ArgumentParser()
p.add_argument("--repo", required=True)
p.add_argument("--out", required=True)
p.add_argument("--git", default="git")
p.add_argument("--only", default="")
a = p.parse_args()
R = a.repo
tmp = tempfile.mkdtemp(prefix="verifier_regression_")
assert os.listdir(tmp) == []
os.makedirs(f"{tmp}/z")
os.makedirs(f"{tmp}/o")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def rewrite(items):
    if "SHA256SUMS.txt" in items:
        items["SHA256SUMS.txt"] = ("\n".join(f"{sha(b)}  {k}" for k, b in sorted(items.items()) if k != "SHA256SUMS.txt") + "\n").encode()


def mutate(src, dst, how, spec):
    z = zipfile.ZipFile(src)
    items = {n: z.read(n) for n in z.namelist() if not n.endswith("/")}
    pick = next(n for n in sorted(items) if n.endswith((".md", ".txt", ".patch")) and n not in ("SHA256SUMS.txt",) and not n.startswith(("verifier/", "tests/", "files/")))
    if how == "content_diff":
        items[pick] += b" "
        rewrite(items)
    elif how == "no_sums":
        items.pop("SHA256SUMS.txt")
    elif how == "extra_file":
        items["zzz_extra_file.txt"] = b"not part of this package\n"
        rewrite(items)
    elif how == "missing_file":
        items.pop(spec["missing"])
        rewrite(items)
    elif how == "bad_json":
        items[spec["json"]] = b'{"broken": '
        rewrite(items)
    elif how == "unknown_tool":
        k, old, new = spec["tool"]
        assert old in items[k], (k, old)
        items[k] = items[k].replace(old, new)
        rewrite(items)
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zf:
        for k in sorted(items):
            zf.writestr(k, items[k])
    return pick if how == "content_diff" else how


V = {}
V["PIT"] = dict(script=f"{R}/evidence/2026-11-05_institutional_pit/verifier/verify_review_package.py", zip="data/reports/PIT_institutional_review.zip",
                args=["--commit", "8f0b6bf3d881c08c83867f10249aa5ff710eb8ff", "--integ", "E:/aqt-integ-pit2", "--old-integ", "E:/aqt-integ", "--integ-head", "24b54d0f6da029dad8a09c86d47005e64f4dd101",
                      "--prod-before", f"{R}/evidence/2026-11-05_institutional_pit/isolation/prod_containers_before.txt", "--expect-pit", "438", "--expect-integ", "525", "--list", "@TMP/l.txt"],
                bad_commit=["--commit", "1234567890abcdef1234567890abcdef12345678"], missing="02_changed_files/" + "__FIRST__", json=None, tool=None)
V["RECONCILIATION"] = dict(script=f"{R}/evidence/2026-11-07_reconciliation_review/verifier/verify_reconciliation_package.py", zip="data/reports/RECONCILIATION_review.zip",
                           args=["--integ-commit", "8e77d745dacfdf2152a1c6ef3cfd4107bdedd1f8", "--review-commit", "003377643ed2d651a944833e3c39ce700e878d0c", "--integ", "E:/aqt-integ-pit2",
                                 "--prod-before", f"{R}/evidence/2026-11-07_reconciliation_review/prod_containers_before.txt", "--expect-integ", "545"],
                           bad_commit=["--integ-commit", "1234567890abcdef1234567890abcdef12345678"], missing="READINESS_TRUTH_TABLE.md",
                           json="sandbox/before_after_table_audit.json", tool=("job_2065/original/verify_job_2065_production_readonly.json", b'"method_version": "2026-11-05.2"', b'"method_version": "2030-01-01.9"'))
V["SNAPSHOT"] = dict(script=f"{R}/evidence/2026-11-07_job_snapshot_review/verifier/verify_snapshot_package.py", zip="data/reports/RECONCILIATION_SNAPSHOT_review.zip",
                     args=["--integ-commit", "cf9aa656ab2098ae1adcbd77bbc29a5e14e2ab8c", "--review-commit", "9a5258be9cb5d445a13ae0f7eaf0533c5459fd3b", "--integ", "E:/aqt-integ-pit2",
                           "--prod-before", f"{R}/evidence/2026-11-07_job_snapshot_review/isolation/prod_containers_before.txt", "--expect-integ", "585", "--expect-targeted", "105"],
                     bad_commit=["--integ-commit", "1234567890abcdef1234567890abcdef12345678"], missing="TAMPER_RESULTS.md", json="sandbox/snapshot_golden.json", tool=None)
V["BASELINE"] = dict(script=f"{R}/evidence/2026-11-07_job_baseline_review/verifier/verify_baseline_package.py", zip="data/reports/RECONCILIATION_BASELINE_review.zip",
                     args=["--integ-commit", "7889bbd2f52bef36ee13c82f2bfc4b2665d6e78e", "--review-commit", "26642aa66cd5074e2d6ec909da44fe7f7dd22dde", "--integ", "E:/aqt-integ-pit2",
                           "--prod-before", f"{R}/evidence/2026-11-07_job_baseline_review/isolation/prod_containers_before.txt", "--expect-integ", "608", "--expect-targeted", "127"],
                     bad_commit=["--integ-commit", "1234567890abcdef1234567890abcdef12345678"], missing="PRE_SNAPSHOT_TAMPER_RESULTS.md", json="sandbox/job_2065_baseline_manifest_check.json",
                     tool=("job_2065/original/verify_job_2065_production_readonly.json", b'"method_version": "2026-11-05.2"', b'"method_version": "2030-01-01.9"'))
for n in (7, 8, 9):
    V[f"SOURCE_PR{n}"] = dict(script=f"{R}/evidence/2026-11-07_source_packages/verifier/verify_source_package.py", zip=f"data/reports/PR{n}_source_review.zip", args=[],
                              bad_commit=None, missing="README.md", json="PACKAGE_MANIFEST.json", tool=None, source=True)

only = [x for x in a.only.split(",") if x] or list(V)
rows, bad_rows = [], []


def run(name, label, zp, extra_args, need_nonzero, script_args):
    out = f"{tmp}/o/{name}_{label}.txt"
    cmd = [sys.executable, "-I", "-B", V[name]["script"], "--zip", zp, "--repo", R, "--git", a.git, "--out", out] + script_args + extra_args
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    text = r.stdout + r.stderr
    summ = next((l for l in text.splitlines() if l.startswith("SUMMARY")), "(no SUMMARY line)")
    fail_lines = [l[:170] for l in text.splitlines() if l.startswith("[FAIL]")]
    traceback = "Traceback (most recent call last)" in text
    if need_nonzero:
        ok = r.returncode != 0 and not traceback and bool(fail_lines) and summ != "(no SUMMARY line)"
    else:
        ok = r.returncode == 0 and "ALL CHECKS PASSED" in summ and not traceback
    row = {"verifier": name, "case": label, "exit_code": r.returncode, "summary": summ[:200], "first_failure": fail_lines[0] if fail_lines else "", "traceback": traceback, "as_required": ok, "output": out}
    rows.append(row)
    if not ok:
        bad_rows.append(row)
    print(f"{'OK  ' if ok else 'BAD '} {name:15s} {label:14s} exit={r.returncode} {summ[:60]} | {row['first_failure'][:90]}")


for name in only:
    v = V[name]
    src = f"{R}/{v['zip']}"
    sargs = [x.replace("@TMP", tmp) for x in v["args"]]
    z0 = f"{tmp}/z/{name}_original.zip"
    open(z0, "wb").write(open(src, "rb").read())
    run(name, "original", z0, [], False, sargs)
    zi = zipfile.ZipFile(z0)
    first_changed = next((n for n in zi.namelist() if n.startswith("02_changed_files/")), None)
    spec = {"missing": v["missing"].replace("__FIRST__", "") if name != "PIT" else first_changed, "json": v["json"], "tool": v["tool"]}
    for how in ("content_diff", "no_sums", "extra_file", "missing_file", "bad_json", "unknown_tool"):
        if how == "bad_json" and not v["json"]:
            continue
        if how == "unknown_tool" and not v["tool"] and not v.get("source"):
            continue
        zt = f"{tmp}/z/{name}_{how}.zip"
        if v.get("source") and how == "unknown_tool":
            z = zipfile.ZipFile(z0)
            items = {n: z.read(n) for n in z.namelist() if not n.endswith("/")}
            items["PACKAGE_MANIFEST.json"] = items["PACKAGE_MANIFEST.json"].replace(b'"aqt.source_review_package/1"', b'"aqt.source_review_package/99"')
            rewrite(items)
            with zipfile.ZipFile(zt, "w", zipfile.ZIP_DEFLATED) as zf:
                for k in sorted(items):
                    zf.writestr(k, items[k])
        else:
            mutate(z0, zt, how, spec)
        run(name, how, zt, [], True, sargs)
    if v.get("bad_commit"):
        bargs = list(sargs)
        k = v["bad_commit"][0]
        bargs[bargs.index(k) + 1] = v["bad_commit"][1]
        run(name, "bad_commit", z0, [], True, bargs)
    elif v.get("source"):  # the claimed head does not exist
        z = zipfile.ZipFile(z0)
        items = {n: z.read(n) for n in z.namelist() if not n.endswith("/")}
        mf = json.loads(items["PACKAGE_MANIFEST.json"])
        mf["remote_head"] = "1234567890abcdef1234567890abcdef12345678"
        items["PACKAGE_MANIFEST.json"] = (json.dumps(mf, indent=1, sort_keys=True) + "\n").encode()
        rewrite(items)
        zt = f"{tmp}/z/{name}_bad_commit.zip"
        with zipfile.ZipFile(zt, "w", zipfile.ZIP_DEFLATED) as zf:
            for k in sorted(items):
                zf.writestr(k, items[k])
        run(name, "bad_commit", zt, [], True, sargs)
    zn = f"{tmp}/z/{name}_not_a_zip.zip"
    open(zn, "wb").write(b"this is not a zip file\n")
    run(name, "not_a_zip", zn, [], True, sargs)

res = {"fresh_directory": tmp, "python": sys.version.split()[0], "cases": len(rows), "as_required": len(rows) - len(bad_rows), "failures": bad_rows, "rows": rows}
json.dump(res, open(a.out, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1, sort_keys=True)
print(f"cases={len(rows)} as_required={len(rows) - len(bad_rows)} fresh_directory={tmp}")
sys.exit(0 if not bad_rows else 1)
