# AGENTS.md — infrastructure/

Dockerfiles, nginx, monitoring, ops scripts.

## Rules

1. Images are multi-stage, pinned by digest-or-version, **non-root**, with
   HEALTHCHECK and graceful shutdown.
2. No secrets in images, ENV layers or build args of secrets.
3. Compose: health checks + restart policies + persistent volumes + internal
   networks; dev and prod overrides stay separate.
4. Nginx: hide server tokens, forward `X-Correlation-ID`, no direct exposure
   of DB/Redis/backend in production.
5. Validate changes with `docker compose -f docker-compose.yml config -q`
   and full image builds before declaring done.
