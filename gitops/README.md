# GitOps — ShopPilot AI

Single source of truth consumed by ArgoCD (app cluster).
**Never `kubectl apply` from your machine** — changes land here and ArgoCD syncs them.

## Layout
- `apps/backend` — FastAPI API (Deployment + Service, probes on /api/health*)
- `apps/worker` — Celery worker (Deployment)
- `apps/frontend` — Next.js admin dashboard (Deployment + Service)
- `apps/widget` — Chat widget (nginx, Deployment + Service)
- `apps/redis` — In-cluster Redis (Deployment + Service)

## How images are updated
Jenkins CI rewrites the `image:` tag in each `apps/<name>/deployment.yaml`
(tag format: `<git-sha>-<build-number>`, immutable in ECR) and pushes a commit.
ArgoCD auto-syncs to the new tag. Humans roll back by reverting a commit.

Secrets are NOT stored here — they come from AWS Secrets Manager / External
Secrets (wired in Phase 5).
