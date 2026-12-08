# Coding Standards

## Python (backend)

- Python 3.12+, full type hints, `mypy --strict` clean.
- `ruff` for lint + format; line length 100.
- SOLID / DRY / KISS; controllers thin; business logic in services; SQL in
  repositories; async where I/O-bound.
- No hardcoded configuration — everything from `Settings`.
- No circular imports; no global mutable state.
- Docstrings on public functions/classes.
- Errors extend `AppError`; never bare `Exception` to the API layer.

## TypeScript (frontend)

- Strict TS; ESLint (next config); no `any` without justification.
- TanStack Query for server state; forms via React Hook Form + Zod.
- No business logic in Next.js; no direct `fetch` outside `src/lib/api.ts`.

## Universal

- Tests for critical behavior; never silently skip a failing test.
- No TODO-stubs masquerading as features; unconfigured integrations raise
  explicit `ConfigurationError`.
- Commits/PRs: small, focused, described against the implementation tracker.
