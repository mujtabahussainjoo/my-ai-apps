# AGENTS.md — ShopPilot AI Platform (root)

Enterprise AI E-Commerce Assistant Platform: FastAPI backend, Next.js admin
dashboard + chat widget, PostgreSQL/pgvector, Redis, LangGraph multi-agent
engine, Magento integration.

## Repository map

| Path | Scope |
|---|---|
| `backend/` | FastAPI API, services, AI engine, database, evaluation |
| `frontend/admin-dashboard/` | Next.js enterprise admin console |
| `frontend/chat-widget/` | Embeddable customer chat widget (Phase 8) |
| `config/` | Runtime agent/prompt/guardrail/model definitions (Markdown + YAML) |
| `docs/` | Architecture, API, security, deployment, AI documentation |
| `infrastructure/` | Dockerfiles, nginx, monitoring |

Scoped `AGENTS.md` files live in each major directory and take precedence for
their subtree. Read the nearest one before touching code.

## Global rules (all code)

1. **Read `IMPLEMENTATION_STATUS.md` first** — implement the next incomplete
   phase feature; keep it updated with every change.
2. Inspect existing code before creating or overwriting files; preserve
   working functionality.
3. Do not hardcode API keys, provider names, model names or tenant IDs.
4. Never expose secrets: not in code, logs, API responses or browser storage.
5. Never place business logic in API controllers or in Next.js. Never place
   LLM orchestration inside controllers.
6. REST and GraphQL share the same services — never duplicate logic.
7. Tenant identity always comes from the authenticated principal, never from
   client payloads.
8. Validate every change: backend `ruff` + `mypy --strict` + `pytest`;
   frontend `eslint` + `tsc` + `vitest` + `next build`. Fix failures before
   moving on; never silently skip a failing test.
9. Keep development and production configuration separate.
10. Keep the stack deployable via Docker Compose at all times.

## Common commands

```bash
make up          # start full stack (Docker Compose)
make backend-test backend-lint backend-typecheck
make frontend-test frontend-lint frontend-build
docker compose exec backend python -m alembic -c database/alembic.ini upgrade head
```

## Documentation

Architecture entry point: `docs/architecture/system-architecture.md`.
Decisions are recorded as ADRs in `docs/adr/`. Phase deliverables in §21 of
the master spec (`Follow.md` at repo root); status tracked in
`IMPLEMENTATION_STATUS.md`.
