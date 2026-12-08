# Backend Architecture

## Layers

```
api (thin controllers)      app/api/rest/v1, app/api/graphql
services (workflows)        app/services
ai engine (orchestration)   app/ai/*
domain (entities, rules)    app/domain
database (persistence)      app/database/models, repositories
integrations (adapters)     app/integrations
```

### Rules

1. **Controllers are thin.** They validate input schemas, call a service and
   serialize a response. No business logic, no LLM orchestration, no SQL.
2. **REST and GraphQL share services.** `app/services/*` is the single home
   for business workflows; both transports delegate to the same service
   objects via FastAPI dependency injection.
3. **Repositories own SQL.** Services never touch SQLAlchemy sessions
   directly; transactions are managed at the service boundary.
4. **The AI engine is not coupled to Magento.** Agents call tools through the
   tool registry; Magento is one registered integration adapter.
5. **Providers are abstracted.** `app/ai/providers/base.py` defines the LLM
   contract; agents receive provider clients by injection, never by import.
6. **No global mutable state.** Configuration is a cached settings singleton
   provided as a dependency; caches hold derived values only.

## Dependency direction

```
api ──▶ services ──▶ domain ◀── database(repositories)
           │  ▲
           ▼  │
    ai ◀──────┘
```

`domain` imports nothing from the layers above. `ai` may import `domain` and
service interfaces; `api` may import everything. Imports never flow upward.

## Error handling

All errors extend `AppError` (`app/core/exceptions.py`) with a `code`,
`status_code` and message, and are rendered in a single envelope:

```json
{ "error": { "code": "not_found", "message": "…", "details": null } }
```

Missing integrations raise `ConfigurationError` (HTTP 503) with an explicit
message — endpoints never fake success when a third-party service is unset.

## Observability

- `structlog` JSON logging; correlation ID middleware binds a UUID per request.
- Request logs carry method, path, status and latency (health checks excluded).
- Phase 9 adds OpenTelemetry spans and Prometheus metrics.
