# GraphQL API

Exposed at `/graphql` (Strawberry, Phase 2+). Uses the **same service layer**
as REST — queries and mutations are thin wrappers over `app/services/*`.

## Conventions

- Queries mirror REST reads (conversations, agents, models, providers, logs…).
- Mutations mirror REST writes with input types + typed errors.
- Authentication context from the session cookie; per-field authorization
  checks reuse the REST RBAC decorators.
- Relay-style cursor pagination; DataLoader batching for N+1-heavy edges
  (messages per conversation, models per provider).
- Errors are returned as typed union results — never thrown raw.
