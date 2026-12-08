# Docker Deployment

## Images

| Image | Dockerfile | Notes |
|---|---|---|
| Backend (FastAPI) | `infrastructure/docker/backend.Dockerfile` | multi-stage, uv, non-root, healthcheck |
| Worker (Celery) | `infrastructure/docker/worker.Dockerfile` | shares backend deps; graceful shutdown |
| Frontend (Next.js) | `infrastructure/docker/frontend.Dockerfile` | standalone output, non-root |

PostgreSQL image is `pgvector/pgvector:pg16` (pgvector preinstalled). Redis,
Nginx are stock images.

## Services

`postgres`, `redis`, `backend`, `worker`, `frontend`, `nginx` — all with
health checks, restart policies, persistent volumes (`postgres-data`,
`redis-data`) and an internal bridge network.

## Development vs production

- `docker-compose.yml` — dev: bind mounts + reload, exposed ports.
- `docker-compose.prod.yml` — prod: no bind mounts, required secrets
  (`APP_SECRET_KEY`, `JWT_SECRET_KEY`, `POSTGRES_PASSWORD`, `APP_BASE_URL`),
  internal-only DB/Redis/backend ports, nginx as the single ingress.

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
docker compose exec backend python -m alembic -c database/alembic.ini upgrade head
```

Environment variables are documented in `.env.example`. Secrets are never
committed; production secrets should come from your secret manager and be
injected as environment variables.
