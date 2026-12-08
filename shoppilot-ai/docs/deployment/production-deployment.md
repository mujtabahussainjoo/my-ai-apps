# Production Deployment

Deliverable for Phase 9: a production-ready deployment candidate.

## Checklist

1. TLS terminated at load balancer or nginx (443 + HSTS).
2. Secrets injected from a secret manager — nothing committed
   (`ENCRYPTION_KEY`, `SESSION_SECRET`, database/Redis URLs).
3. `APP_ENV=production`; backend refuses to boot without required keys.
4. Alembic migrations applied as a release step before rollout:
   `docker compose exec backend python -m alembic -c database/alembic.ini upgrade head`
5. Persistent volumes for Postgres/Redis with backups.
6. Rate limiting across replicas: set `RATE_LIMIT_BACKEND=redis` (shared
   fixed-window counters; degrades to per-process memory if Redis blips).
7. Observability wired:
   - Backend exposes Prometheus counters at `GET /api/metrics`
     (HTTP requests/latency, chat turns by intent, guardrail blocks, tool
     executions, LLM tokens, worker task outcomes, evaluation runs).
   - Scrape config: `infrastructure/monitoring/prometheus.yml`.
   - Dashboard: `infrastructure/monitoring/grafana-dashboard.json`.
   - Structured JSON logs + correlation IDs (`X-Correlation-ID`) on every
     request; OTEL/Sentry can be attached at the edge later.
8. Resource limits + non-root containers (already enforced in images).
9. Blue/green or rolling deploy via Compose/registry images.

## Release verification (post-deploy)

1. Health: `GET /api/health` and `GET /api/health/ready` (DB + Redis probes).
2. Evaluation regression gate — sync + run the built-in datasets, then run
   the CLI gate (exit 1 blocks promotion):

   ```bash
   curl -X POST .../api/v1/evaluations/datasets/sync
   # trigger runs per dataset, then:
   uv run python -m scripts.eval_gate        # inside backend container
   ```

   Thresholds: `config/evaluation/thresholds.yaml` (per dataset category).
3. Performance smoke test:

   ```bash
   uv run python -m scripts.load_test --base-url https://<host> \
       --endpoint /api/health --requests 200 --concurrency 20
   uv run python -m scripts.load_test --base-url https://<host> \
       --endpoint /api/v1/auth/login --method POST --requests 50 --concurrency 5
   ```

   Fails the shell when the error budget (default 1%) is exceeded.

## Database optimization

- Migration `c4d5e6f7a8b9_performance_indexes` adds covering indexes for the
  hot paths: conversation lookup (tenant + session + status), message history,
  tool-execution audit browsing, evaluation runs and document status polling.
- pgvector: `embedding vector` column on `document_chunks`; for large corpora
  create an HNSW/IVFFlat index on the embedding column once a dimension is
  fixed (documented decision, deferred until model choice is stable).

## Scaling notes

- Backend is stateless → scale replicas behind nginx (rate limiting moves to
  Redis so per-replica counters don't multiply the budget).
- Worker scales independently via queue depth (`default`, `rag`,
  `evaluations` queues).
- Postgres: managed instance or tuned container; pgvector indexes above.
- Redis: single-instance cache/broker/limiter; upgrade to Redis Sentinel or a
  managed service before multi-AZ rollout.
