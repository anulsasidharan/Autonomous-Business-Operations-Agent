# 12 – Docker: Four Containers, One Command

## What are we building?

A multi-stage backend image, a standalone Next.js frontend image, and a Compose stack of four services:
`backend`, `frontend`, `redis`, `qdrant`.

## Why?

Up to this point the demo used fakeredis and an in-memory vector store. Docker is where students see the
**real** dependencies, and — more importantly for this project — where they meet the question every
durable workflow eventually raises: *if the container is replaced, where does the paused approval live?*

It is also the exact shape that maps onto ECS Fargate, Container Apps and Cloud Run in the next stages.

## Which concept does it teach?

Multi-stage builds, non-root containers, health checks and start-up ordering, `$PORT` as the contract
between an image and its orchestrator, and configuration by environment so the same image runs locally and
in three clouds.

---

## 1. The backend image

```dockerfile
FROM python:3.12-slim AS builder          # stage 1: build the virtualenv (needs build-essential)
RUN python -m venv /opt/venv && /opt/venv/bin/pip install -r requirements.txt

FROM python:3.12-slim AS runtime          # stage 2: runtime only, no compilers
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH=/app:/app/backend \
    DATABASE_URL=sqlite+aiosqlite:////app/data/operations.db \
    CHECKPOINT_DB_PATH=/app/data/checkpoints.db \
    SAMPLE_DATA_DIR=/app/sample_data
RUN ... groupadd --system app && useradd --system --gid app --create-home app
COPY --from=builder /opt/venv /opt/venv
COPY --chown=app:app backend ./backend    # plus agents, rag, memory, integrations, scripts, sample_data
RUN mkdir -p /app/data && chown -R app:app /app/data
USER app
EXPOSE 8002
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS "http://localhost:${PORT:-8002}/health/live" || exit 1
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8002} --proxy-headers --forwarded-allow-ips '*'"]
```

Five things worth pausing on:

- **Build context is the project root** (`docker build -f backend/Dockerfile .`) because the image needs
  `agents/`, `rag/`, `memory/` and `integrations/` as well as `backend/`. `PYTHONPATH=/app:/app/backend`
  is the container version of the `PYTHONPATH` rule from `docs/CONVENTIONS.md`.
- **Non-root.** The `app` user owns `/app/data` — which is where **both** SQLite files live, the business
  database *and* `checkpoints.db`.
- **`/health/live` for the health check**, not `/health/ready`. The comment says why: *"Keep it cheap:
  /health/live does no I/O."* A readiness probe that queries Qdrant on every tick would restart the
  container whenever Qdrant hiccuped.
- **`$PORT`, with a default.** `CMD ["sh","-c","exec uvicorn ... --port ${PORT:-8002} ..."]`. Cloud Run,
  Container Apps and the ECS task definition all inject `PORT`; `exec` keeps uvicorn as PID 1 so it still
  receives `SIGTERM` for a graceful shutdown. Project 2 hard-coded its port and needed a fix before its
  first real deploy — this project does not (see `15-cloud-deployment.md` §6).
- **`--proxy-headers --forwarded-allow-ips '*'`** so the app sees the real scheme and client IP behind an
  ALB / Application Gateway / Cloud Run front end.

The frontend image is the standard three-stage Next.js build (`deps → builder → runner`), running as
`nextjs` (uid 1001), serving `.next/standalone`, with `NEXT_PUBLIC_API_URL` as a **build arg** because
`NEXT_PUBLIC_*` values are inlined at build time.

## 2. The Compose stack

| Service | Image | Port | Health check |
|---|---|---|---|
| `backend` | built from `backend/Dockerfile` (context `.`) | 8002 | `curl /health/ready` |
| `frontend` | built from `frontend/Dockerfile` | 3002 | `wget /api/health` |
| `redis` | `redis:7-alpine` | 6379 | `redis-cli ping` |
| `qdrant` | `qdrant/qdrant:latest` | 6333 | a bash `/dev/tcp` probe |

The backend `depends_on` redis and qdrant with **`condition: service_healthy`**, and the frontend depends
on the backend being healthy — so nothing starts against a half-open dependency. Compose overrides the
offline defaults:

```yaml
REDIS_URL: redis://redis:6379/0
VECTOR_STORE: qdrant
QDRANT_URL: http://qdrant:6333
CORS_ORIGINS: http://localhost:3002
CRM_MODE: mock
EMAIL_MODE: mock
CALENDAR_MODE: mock
```

Named volumes (`backend_data`, `redis_data`, `qdrant_data`) with `restart: unless-stopped` on every
service.

## 3. The volume that matters most

`backend_data:/app/data` holds two SQLite files:

```text
/app/data/operations.db     the business database
/app/data/checkpoints.db    the LangGraph checkpoints - i.e. every paused approval
```

Delete that volume (`docker compose down -v`) with a run waiting for approval, bring the stack back up,
and the approve call fails with `workflow is not waiting for approval`: the row in `workflow_runs` says
`waiting_for_approval` but the graph state is gone. That is the single most instructive accident you can
stage in this project, and it is why the production answer is a Postgres checkpointer, not a volume.

`tests/deployment/test_deployment_config.py` pins the compose file (four services, ports 8002/3002, every
service healthchecked and restarting, named volumes) so this cannot rot.

## 4. What changes when you switch to Docker

Nothing in the code. `get_redis()` reads `REDIS_URL`, `get_vector_store()` reads `VECTOR_STORE`, and both
return a different implementation of the same interface. `/health/ready` is the proof.

## Files to open

- `backend/Dockerfile`, `frontend/Dockerfile`
- `docker-compose.yml`
- `.dockerignore` – note `data/`, `*.db`, `.env` and `tests/` are excluded
- `deployment/docker/docker-compose.prod.yml` – the same stack from a registry instead of a build context
- `deployment/docker/README.md`
- `tests/deployment/test_deployment_config.py`

## Command to run

```bash
docker compose up --build          # or: make docker
docker compose ps
curl -s localhost:8002/health/ready | python -m json.tool
curl -s localhost:3002/api/health
docker compose down                # keep the volumes (and the paused approvals)
docker compose down -v             # delete them
```

Qdrant's dashboard is on <http://localhost:6333/dashboard>.

## What students should observe

All four containers reach `healthy`, and `/health/ready` now names real services instead of in-process
fakes:

```json
{
    "status": "ready",
    "checks": {
        "database":     {"status": "ok", "detail": "sqlite"},
        "redis":        {"status": "ok", "detail": "real"},
        "vector_store": {"status": "ok", "detail": "qdrant http://qdrant:6333"},
        "llm":          {"status": "ok", "detail": {"llm_provider": "fake", "llm_model": "fake-chat", "...": "..."}},
        "integrations": {"crm": {"status": "ok", "detail": "mock"},
                         "email": {"status": "ok", "detail": "mock"},
                         "calendar": {"status": "ok", "detail": "mock"}}
    }
}
```

```text
$ curl -s localhost:3002/api/health
{"status":"ok","service":"meridian-ops-frontend"}
```

Compare with the local run, which reports `"redis": "fake"` and `"vector_store": "memory (44 chunks)"`.
Then run the same lead through this stack and confirm the qualification is identical — `high fit (score
86.0) -> book_meeting`. The scores come from `agents/rules.py`, not from the infrastructure.

## Modification students can try

1. `docker compose stop qdrant` and re-run a lead. `/health/ready` turns `degraded`, `knowledge_lookup`
   returns 0 snippets, and the drafted reply falls back to the template with no citations — the workflow
   degrades instead of crashing. Bring Qdrant back and compare.
2. Start a run, wait for `waiting_for_approval`, then `docker compose restart backend`. Approve. It works.
   Now do it again with `docker compose down -v` in the middle. It does not. Ask the room which of those
   two the production system must survive.

## Common errors

- Building the backend image from inside `backend/` — the context must be the project root.
- `depends_on` without `condition: service_healthy`: the backend starts before Qdrant accepts requests.
- Port 8002 already in use by a local `uvicorn`; `docker ps` before debugging phantom results.
- Editing code and not rebuilding: `docker compose up --build`.
- Expecting `data/` from your laptop to appear in the container — `.dockerignore` excludes it on purpose,
  and the container has its own volume. Re-seed inside the container (it happens automatically at startup).
- Setting `PORT` in Compose without changing the published port mapping. The image honours `$PORT`; the
  `ports:` entry must agree.

## Production extension

Pin image digests, add `docker scout` / Trivy scanning in CI (`.github/workflows/security.yml` already
does), push to a registry per cloud, move Qdrant to Qdrant Cloud and Redis to a managed cache — and, most
importantly for this project, move the checkpointer off the container volume onto Postgres so replacing a
container can never orphan a paused approval.
