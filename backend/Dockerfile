# syntax=docker/dockerfile:1.7
# ------------------------------------------------------------------
# Meridian operations backend - multi-stage build
#   build context = project root (docker build -f backend/Dockerfile .)
# ------------------------------------------------------------------

# ---------- stage 1: build wheels / virtualenv ----------
FROM python:3.12-slim AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /build
RUN apt-get update && apt-get install -y --no-install-recommends build-essential && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN python -m venv /opt/venv && /opt/venv/bin/pip install --upgrade pip && /opt/venv/bin/pip install -r requirements.txt

# ---------- stage 2: slim runtime ----------
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH=/app:/app/backend \
    DATABASE_URL=sqlite+aiosqlite:////app/data/operations.db \
    CHECKPOINT_DB_PATH=/app/data/checkpoints.db \
    SAMPLE_DATA_DIR=/app/sample_data
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/* \
    && groupadd --system app && useradd --system --gid app --create-home app
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY --chown=app:app backend ./backend
COPY --chown=app:app agents ./agents
COPY --chown=app:app rag ./rag
COPY --chown=app:app memory ./memory
COPY --chown=app:app integrations ./integrations
COPY --chown=app:app scripts ./scripts
COPY --chown=app:app sample_data ./sample_data
COPY --chown=app:app pyproject.toml ./
RUN mkdir -p /app/data && chown -R app:app /app/data
USER app
EXPOSE 8002
# TEACHING POINT: the orchestrator (Compose/ECS/Container Apps/Cloud Run) uses this to decide if the
# container is healthy. Keep it cheap: /health/live does no I/O.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 CMD curl -fsS "http://localhost:${PORT:-8002}/health/live" || exit 1
# uvicorn handles SIGTERM for graceful shutdown; --proxy-headers trusts the load balancer's X-Forwarded-*.
# TEACHING POINT: the platform tells the container which port to listen on via $PORT
# (Cloud Run, Container Apps and our ECS task definition all set it). `exec` keeps uvicorn
# as PID 1 so it still receives SIGTERM for a graceful shutdown.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8002} --proxy-headers --forwarded-allow-ips '*'"]
