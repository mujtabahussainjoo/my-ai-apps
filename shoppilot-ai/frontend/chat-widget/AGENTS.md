# AGENTS.md — frontend/chat-widget/

Embeddable customer-facing chat widget (Phase 8): streaming responses,
conversation history, feedback, branding configuration, session persistence,
mobile responsive.

## Rules

- Bundle must stay small and dependency-light; avoid heavy UI kits here.
- Talk only to the public widget API (`/api/v1/chat` + feedback endpoints).
- No admin functionality, no access to tenant configuration beyond the
  published branding config.
- Customer PII typed/validated with Zod; nothing sensitive persisted to
  browser storage beyond the session ID.
- All interactive states handled: loading, streaming, error, retry.
