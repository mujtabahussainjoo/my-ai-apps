# AGENTS.md — backend/

FastAPI application: thin REST/GraphQL API, service layer, AI engine,
database repositories, evaluation framework.

## Layout

- `app/api/` — thin controllers only (validation, DI, serialization)
- `app/services/` — business workflows shared by REST + GraphQL
- `app/domain/` — entities and domain rules per bounded context
- `app/ai/` — agents, orchestration, RAG, guardrails, context, providers, tools
- `app/integrations/` — external system adapters (Magento first)
- `app/core/` — config, security, logging, middleware, exceptions
- `database/` — SQLAlchemy models, repositories, Alembic migrations
- `evaluation/` — datasets, evaluators, metrics, regression
- `tests/` — mirrors app structure; external services always mocked

## Conventions

- Python 3.12, full type hints, `mypy --strict` must pass.
- `ruff` lint + format; line length 100.
- Errors extend `AppError` (`app/core/exceptions.py`) — single error envelope.
- Configuration via `get_settings()` dependency; no hardcoded values.
- Async-first for I/O; repositories own all SQL.
- Public functions get docstrings.

## Restrictions

- Never import `langgraph` outside `app/ai/orchestration/`.
- Never call LLM providers directly outside `app/ai/providers/`.
- Never touch raw SQL outside `database/`.
- Never let agents import integrations directly — go through the tool registry.
- Tests must not require real API keys; mock providers and integrations.

## Validate before finishing

```bash
cd backend && uv run ruff check . && uv run ruff format --check .
uv run mypy app && uv run pytest
```
