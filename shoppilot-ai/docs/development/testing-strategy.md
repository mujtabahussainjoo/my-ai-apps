# Testing Strategy

## Backend (pytest)

| Layer | Location | Notes |
|---|---|---|
| Unit | `tests/unit` | services, guardrails, context, RAG pieces |
| API | `tests/api` | FastAPI TestClient/ASGI, real app factory |
| Integration | `tests/integration` | `@pytest.mark.integration`, requires Docker services |
| Agents/RAG/guardrails | dedicated dirs | external LLMs and e-commerce APIs are mocked |
| Security | guardrail + cross-tenant probes | always run, no API keys required |

Rule: the basic suite must run anywhere — no real provider credentials.

## Frontend

- Vitest + Testing Library unit/component tests (`tests/unit`).
- Playwright E2E for dashboard workflows (Phase 6+).

## Infrastructure

- Docker image builds validated in CI; compose config validated
  (`docker compose config -q`); migration + healthcheck checks.

## CI

GitHub Actions: backend job (ruff → mypy → pytest), frontend job (eslint →
tsc → vitest → build), docker job (compose config + image builds). See
`.github/workflows/ci.yml`.
