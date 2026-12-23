# Base image pinned by digest (python:3.12-slim of 2026-11-05, Python 3.12.16); packages pinned by requirements.lock with sha256 hashes
FROM python:3.12-slim@sha256:e695ab189fa2d082b1c61c69a6b888a5adeca61ceeccad107b1ed2a125721a9e
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=Asia/Taipei
WORKDIR /app
COPY pyproject.toml requirements.lock ./
RUN pip install --no-cache-dir --require-hashes -r requirements.lock
COPY . .
# set by scripts\build-release.ps1: an image always says which commit it is
ARG AQT_BUILD_COMMIT=unknown
ENV AQT_BUILD_COMMIT=$AQT_BUILD_COMMIT
LABEL org.opencontainers.image.revision=$AQT_BUILD_COMMIT
RUN useradd -m -u 1000 aqt && mkdir -p /data/raw /data/logs /data/reports && chown -R aqt /app /data
USER aqt
CMD ["python", "-m", "aqt.cli", "api"]
