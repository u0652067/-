"""Read-only re-validation of every review artifact from a FRESH temporary directory (stdlib only; changes no code, no database, no repository file).

  python -I -B revalidate.py --repo E:\\自我成長股票分析 --manifest <RELEASE_REVIEW_MANIFEST.json> --out <summary.json> [--git git]

1. a brand-new empty directory is created (mkdtemp); every zip of data/reports is COPIED into it; nothing is ever deleted
2. SHA-256 and CRC of every copy are recomputed and compared with the release manifest; a zip's own SHA256SUMS (if it has one) is recomputed per member
3. the job 2065 baseline: canonical SHA-256 recomputed from the copy inside the baseline zip, compared with the pin in the code copy and with the manifest
4. the four independent verifiers are run on the untouched copies (expected: ALL CHECKS PASSED)
5. a DELIBERATE difference is made in a copy and the verifier is run again; it must report a failure WITHOUT relying on the zip's own manifest:
     (a) one member changed and SHA256SUMS.txt rewritten so that it AGREES with the changed content
     (b) SHA256SUMS.txt removed altogether
   exit code != 0 / a FAIL line is the expected, correct outcome of (a) and (b)
"""
import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile

p = argparse.ArgumentParser()
p.add_argument("--repo", required=True)
p.add_argument("--manifest", required=True)
p.add_argument("--out", required=True)
p.add_argument("--git", default="git")
p.add_argument("--only", default="", help="comma separated verifier names to run (default all)")
a = p.parse_args()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


man = json.load(open(a.manifest, encoding="utf-8"))
tmp = tempfile.mkdtemp(prefix="relreview_fresh_")
assert os.listdir(tmp) == []
res = {"fresh_directory": tmp, "python": sys.version.split()[0], "isolated": bool(sys.flags.isolated), "artifacts": [], "baseline": {}, "verifiers": []}
print("fresh directory:", tmp)
os.makedirs(f"{tmp}/copies")
copies = {}
for art in man["review_artifacts"]:
    src = f"{a.repo}/{art['path']}"
    data = open(src, "rb").read()
    dst = f"{tmp}/copies/{os.path.basename(art['path'])}"
    open(dst, "wb").write(data)
    copies[art["path"]] = dst
    z = zipfile.ZipFile(io.BytesIO(data))
    names = [n for n in z.namelist() if not n.endswith("/")]
    row = {"path": art["path"], "sha256": sha(data), "sha256_in_manifest": art["sha256"], "match": sha(data) == art["sha256"], "bytes": len(data),
           "crc_ok": z.testzip() is None, "members": len(names)}
    if "SHA256SUMS.txt" in names:
        sums = dict(reversed(l.split("  ", 1)) for l in z.read("SHA256SUMS.txt").decode().splitlines() if l)
        bad = [n for n in names if n != "SHA256SUMS.txt" and sums.get(n) != sha(z.read(n))]
        row["internal_sha256sums"] = {"listed": len(sums), "mismatch": bad[:5], "ok": not bad and set(sums) == set(names) - {"SHA256SUMS.txt"}}
    else:
        row["internal_sha256sums"] = None
    res["artifacts"].append(row)
    print(f"{'OK  ' if row['match'] and row['crc_ok'] else 'FAIL'} {art['path']}  sha256={row['sha256'][:16]}...  members={len(names)}  internal_sums={row['internal_sha256sums'] and row['internal_sha256sums']['ok']}")

# --- the baseline, recomputed from the copy
bz = zipfile.ZipFile(copies["data/reports/RECONCILIATION_BASELINE_review.zip"])
mf = json.loads(bz.read("job_2065/original/job_2065_baseline_manifest.json"))
manifest_sha = sha(canon(mf).encode())
code = bz.read("code/backend/aqt/data/job_baseline.py").decode()
pin = re.search(r'PINNED_BASELINES = \{2065: "([0-9a-f]{64})"\}', code).group(1)
res["baseline"] = {"canonical_sha256_recomputed": manifest_sha, "pin_in_code_copy": pin, "release_manifest_value": man["job_2065"]["baseline_manifest_canonical_sha256"],
                   "all_equal": manifest_sha == pin == man["job_2065"]["baseline_manifest_canonical_sha256"],
                   "file_sha256_with_trailing_newline": sha(bz.read("job_2065/original/job_2065_baseline_manifest.json")),
                   "file_sha256_equals_manifest_value": sha(bz.read("job_2065/original/job_2065_baseline_manifest.json")) == man["job_2065"]["baseline_manifest_file_sha256_with_trailing_newline"],
                   "sources_sha256_recomputed": {s["file"]: sha(bz.read("job_2065/original/" + s["file"])) == s["sha256"] for s in mf["sources"]}}
print("baseline manifest:", manifest_sha, "pin equal:", res["baseline"]["all_equal"], "sources:", res["baseline"]["sources_sha256_recomputed"])


# --- verifiers
def tamper(zpath, out, how):
    z = zipfile.ZipFile(zpath)
    items = {n: z.read(n) for n in z.namelist() if not n.endswith("/")}
    if how == "member_changed_sums_rewritten":
        target = next(n for n in sorted(items) if n.endswith((".md", ".py", ".txt")) and n != "SHA256SUMS.txt" and not n.startswith("verifier/"))
        items[target] = items[target] + b" "  # one extra space: the smallest possible difference
        if "SHA256SUMS.txt" in items:
            items["SHA256SUMS.txt"] = ("\n".join(f"{sha(b)}  {k}" for k, b in sorted(items.items()) if k != "SHA256SUMS.txt") + "\n").encode()
        what = target
    else:
        items.pop("SHA256SUMS.txt", None)
        what = "SHA256SUMS.txt removed"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for k in sorted(items):
            zf.writestr(k, items[k])
    return what


R = a.repo
GIT = a.git
VER = {
    "PIT": (f"{R}/evidence/2026-11-05_institutional_pit/verifier/verify_review_package.py", "data/reports/PIT_institutional_review.zip",
            ["--commit", "8f0b6bf3d881c08c83867f10249aa5ff710eb8ff", "--integ", "E:/aqt-integ-pit2", "--old-integ", "E:/aqt-integ", "--integ-head", "24b54d0f6da029dad8a09c86d47005e64f4dd101",
             "--prod-before", f"{R}/evidence/2026-11-05_institutional_pit/isolation/prod_containers_before.txt", "--expect-pit", "438", "--expect-integ", "525", "--list", "{tmp}/l.txt"]),
    "RECONCILIATION": (f"{R}/evidence/2026-11-07_reconciliation_review/verifier/verify_reconciliation_package.py", "data/reports/RECONCILIATION_review.zip",
                       ["--integ-commit", "8e77d745dacfdf2152a1c6ef3cfd4107bdedd1f8", "--review-commit", "003377643ed2d651a944833e3c39ce700e878d0c", "--integ", "E:/aqt-integ-pit2",
                        "--prod-before", f"{R}/evidence/2026-11-07_reconciliation_review/prod_containers_before.txt", "--expect-integ", "545"]),
    "SNAPSHOT": (f"{R}/evidence/2026-11-07_job_snapshot_review/verifier/verify_snapshot_package.py", "data/reports/RECONCILIATION_SNAPSHOT_review.zip",
                 ["--integ-commit", "cf9aa656ab2098ae1adcbd77bbc29a5e14e2ab8c", "--review-commit", "9a5258be9cb5d445a13ae0f7eaf0533c5459fd3b", "--integ", "E:/aqt-integ-pit2",
                  "--prod-before", f"{R}/evidence/2026-11-07_job_snapshot_review/isolation/prod_containers_before.txt", "--expect-integ", "585", "--expect-targeted", "105"]),
    "BASELINE": (f"{R}/evidence/2026-11-07_job_baseline_review/verifier/verify_baseline_package.py", "data/reports/RECONCILIATION_BASELINE_review.zip",
                 ["--integ-commit", "7889bbd2f52bef36ee13c82f2bfc4b2665d6e78e", "--review-commit", "26642aa66cd5074e2d6ec909da44fe7f7dd22dde", "--integ", "E:/aqt-integ-pit2",
                  "--prod-before", f"{R}/evidence/2026-11-07_job_baseline_review/isolation/prod_containers_before.txt", "--expect-integ", "608", "--expect-targeted", "127"]),
}
os.makedirs(f"{tmp}/out")
only = [x for x in a.only.split(",") if x] or list(VER)
for name in only:
    script, zpath, extra = VER[name]
    variants = [("original copy", copies[zpath], None)]
    if name in ("SNAPSHOT", "BASELINE", "RECONCILIATION", "PIT"):
        for how in ("member_changed_sums_rewritten", "sums_removed"):
            if how == "sums_removed" and name not in ("SNAPSHOT", "BASELINE"):
                continue
            tz = f"{tmp}/copies/TAMPERED_{how}_{os.path.basename(zpath)}"
            what = tamper(copies[zpath], tz, how)
            variants.append((f"deliberate difference: {how} ({what})", tz, how))
    for label, zp, how in variants:
        out = f"{tmp}/out/{name}_{how or 'original'}.txt"
        cmd = [sys.executable, "-I", "-B", script, "--zip", zp, "--repo", R, "--git", GIT, "--out", out] + [x.replace("{tmp}", tmp) for x in extra]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        text = open(out, encoding="utf-8").read() if os.path.exists(out) else (r.stdout + r.stderr)
        summ = [l for l in text.splitlines() if l.startswith("SUMMARY")] or [("(no SUMMARY; " + (r.stderr.strip().splitlines() or ["no stderr"])[-1][:120] + ")")]
        fails = [l[:160] for l in text.splitlines() if l.startswith("[FAIL]")]
        row = {"verifier": name, "variant": label, "exit_code": r.returncode, "summary": summ[0], "failed_checks": fails[:6], "n_failed_checks": len(fails), "output_file": out,
               "output_sha256": sha(text.encode("utf-8", "replace"))}
        if how is None:
            row["expected"] = "ALL CHECKS PASSED, exit 0"
            row["as_expected"] = r.returncode == 0 and "ALL CHECKS PASSED" in summ[0]
        else:
            row["expected"] = "detected: non-zero exit and a failed check (or a refusal), zip manifest not trusted"
            row["as_expected"] = r.returncode != 0
        res["verifiers"].append(row)
        print(f"{'OK  ' if row['as_expected'] else 'DIFF'} {name:15s} {label[:70]:70s} exit={r.returncode} {summ[0][:70]}")
json.dump(res, open(a.out, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1, sort_keys=True)
print("summary written:", a.out)
sys.exit(0)
