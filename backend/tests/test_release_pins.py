"""The release image is reproducible: pinned base image digest, every package pinned with a sha256 hash,
and build-release refuses to build when it cannot refresh origin/main. Static checks of the files only."""
import os
import re

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(BACKEND)


def _read(*p):
    with open(os.path.join(*p), encoding="utf-8") as fh:
        return fh.read()


def test_dockerfile_pins_the_base_image_and_installs_only_the_hashed_lock():
    docker = _read(BACKEND, "Dockerfile")
    assert re.search(r"^FROM python:3\.12-slim@sha256:[0-9a-f]{64}$", docker, re.M)
    assert "pip install --no-cache-dir --require-hashes -r requirements.lock" in docker
    assert not re.search(r'pip install[^\n]*">=', docker)  # no floating version ranges left
    assert "ARG AQT_BUILD_COMMIT" in docker  # the image still says which commit it is


def test_every_locked_package_is_exact_and_hashed():
    pins, cur = {}, None
    for line in _read(BACKEND, "requirements.lock").splitlines():
        t = line.strip().rstrip("\\").strip()
        if not t or t.startswith("#"):
            continue
        m = re.fullmatch(r"([A-Za-z0-9_.\-]+)==([^\s;]+)", t)
        if m:
            cur = m.group(1).lower()
            pins[cur] = []
            continue
        h = re.fullmatch(r"--hash=sha256:([0-9a-f]{64})", t)
        assert h and cur, f"not an exact pin or a sha256 hash: {line}"
        pins[cur].append(h.group(1))
    assert len(pins) >= 40 and all(pins.values())
    for need in ("sqlalchemy", "alembic", "fastapi", "psycopg", "apscheduler", "pandas"):
        assert need in pins


def test_build_release_stops_when_git_fetch_fails():
    ps = _read(ROOT, "scripts", "build-release.ps1")
    assert "if ((Test-Native git fetch -q origin) -ne 0) { throw" in ps
    assert "git fetch -q origin | Out-Null" not in ps
