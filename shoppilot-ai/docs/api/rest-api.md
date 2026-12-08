# REST API

Base URL: `/api/v1` — OpenAPI docs at `/api/docs` (non-production).

## Versioned resources (Phase 2+)

| Endpoint | Purpose |
|---|---|
| `/api/v1/auth/*` | login, logout, session, password reset |
| `/api/v1/tenants` | tenant management |
| `/api/v1/stores` | store + integration management |
| `/api/v1/chat` | customer chat turn (SSE streaming) |
| `/api/v1/conversations` | conversation browsing, messages, summaries |
| `/api/v1/agents` | agent configs, versions, execution history, test runs |
| `/api/v1/models` | model registry, per-purpose assignments |
| `/api/v1/providers` | provider config, connection test, health |
| `/api/v1/configurations` | platform + tenant settings |
| `/api/v1/guardrails` | guardrail policies |
| `/api/v1/knowledge-base` | collections, documents, ingestion, retrieval test |
| `/api/v1/evaluations` | datasets, runs, reports |
| `/api/v1/analytics` | usage, cost, resolution metrics |
| `/api/v1/logs` | structured log/event browsing |
| `/api/v1/integrations` | Magento connection management |

## Conventions

- Pagination: `?page`/`?page_size` with envelope `{items, total, page, page_size}`.
- Filtering & sorting: `?filter[field]=…`, `?sort=-created_at`.
- Errors: single envelope `{"error": {code, message, details}}`.
- Auth: session cookie (`shoppilot_session`, HTTP-only) + `X-CSRF-Token` on
  mutations; bearer tokens reserved for machine clients.
- Rate limiting: per-client sliding window, `429` + `Retry-After`.

## Shipped in Phase 1

| Endpoint | Description |
|---|---|
| `GET /api/health` | liveness |
| `GET /api/health/ready` | readiness incl. database + redis checks |
