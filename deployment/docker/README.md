# Docker (local + production-style)

| File | Purpose |
|------|---------|
| `../../docker-compose.yml` | Local development stack, builds images from source |
| `docker-compose.prod.yml` | Runs **prebuilt** images from a registry (ECR / ACR / Artifact Registry) |
| `../../backend/Dockerfile` | Multi-stage Python image, non-root, healthcheck |
| `../../frontend/Dockerfile` | Multi-stage Next.js standalone image |

## Local

```bash
docker compose up --build            # from the project root
docker compose ps                    # all four services should be "healthy"
curl http://localhost:8002/health/ready
docker compose down -v               # stop and remove volumes
```

## Build & push images (what CI does)

```bash
docker build -f backend/Dockerfile -t $REGISTRY/backend:$TAG .
docker build -f frontend/Dockerfile --build-arg NEXT_PUBLIC_API_URL=https://api.example.com -t $REGISTRY/frontend:$TAG frontend
docker push $REGISTRY/backend:$TAG && docker push $REGISTRY/frontend:$TAG
```

## Image design choices

* **Multi-stage** - build tools never reach the runtime image (smaller, fewer CVEs).
* **Non-root** user `app` / `nextjs`.
* **HEALTHCHECK** calls `/health/live` (backend) and `/api/health` (frontend).
* **Signals** - uvicorn and Node handle SIGTERM, so orchestrators can stop containers gracefully.
* **Configuration only via environment variables** - identical image in dev, staging and prod.
