# ADR-0001: Monorepo with separate Next.js frontends and FastAPI backend

**Status:** Accepted · **Date:** 2026-12-05

## Context

The platform needs an enterprise admin dashboard, an embeddable customer chat
widget, and a multi-agent AI backend. Teams deliver these at different speeds.

## Decision

Single repository (`shoppilot-ai/`) with strict directory separation:
`frontend/admin-dashboard`, `frontend/chat-widget` (independent Next.js apps),
`backend` (FastAPI), `infrastructure`, `config`, `docs`. Shared code between
the two frontends is not forced; duplication of a few primitives is preferred
over a shared-package build pipeline until justified.

## Consequences

- One CI pipeline covers lint/type/tests/builds for both stacks.
- Clean architecture boundaries are enforced by directory-scoped `AGENTS.md`
  files rather than package boundaries.
- Cross-app design-token drift is a risk; Phase 6 mitigates with a shared
  Tailwind theme file.
