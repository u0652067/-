# Base image pinned by digest (python:3.12-slim of 2026-11-05, Python 3.12.16); packages pinned by requirements.lock
FROM python:3.12-slim@sha256:e695ab189fa2d082b1c61c69a6b888a5adeca61ceeccad107b1ed2a125721a9e
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=Asia/Taipei
WORKDIR /app
COPY pyproject.toml requirements.lock ./
RUN pip install --no-cache-dir -c requirements.lock "fastapi>=0.115" "uvicorn[standard]>=0.30" "sqlalchemy>=2.0.30" "psycopg[binary]>=3.2" \
    "alembic>=1.13" "pydantic>=2.7" "pydantic-settings>=2.3" "httpx>=0.27" "pandas>=2.2" "numpy>=1.26" "apscheduler>=3.10,<4" \
    "pytest>=8"
COPY . .
RUN useradd -m -u 1000 aqt && mkdir -p /data/raw /data/logs /data/reports && chown -R aqt /app /data
USER aqt
CMD ["python", "-m", "aqt.cli", "api"]
