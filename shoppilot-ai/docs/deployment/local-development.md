# Local Development

## Prerequisites

- Docker + Docker Compose
- Node 24 (frontend tooling outside Docker, optional)
- Python 3.12 + [uv](https://docs.astral.sh/uv/) (backend tooling outside Docker, optional)

## Quick start (Docker Compose)

```bash
cp .env.example .env          # fill in what you need; dev works without secrets
docker compose up -d --build
docker compose exec backend python -m alembic -c database/alembic.ini upgrade head
```

- Admin dashboard: http://localhost:3000
- Backend API: http://localhost:8011 while the host-port override in `.env` is active (canonical: 8000) (docs at `/api/docs`)
- Health: http://localhost:8011/api/health while the override is active · readiness at `/api/health/ready`
- Nginx entrypoint: http://localhost

The stack ships real health-checked dependencies (pgvector Postgres, Redis)
and a Celery worker; the AI engine needs a provider API key to serve real
completions (configure it in the dashboard once Phase 3 lands).

## Outside Docker

```bash
# backend
cd backend && uv sync --extra ai --group dev
uv run uvicorn app.main:app --reload --port 8000

# frontend
cd frontend/admin-dashboard && npm install --legacy-peer-deps
npm run dev
```

Set `DATABASE_URL`/`REDIS_URL` to `localhost` values when running outside Docker.

## Make targets

`make help` lists every command (up, down, logs, lint, test, migrate, seed…).
