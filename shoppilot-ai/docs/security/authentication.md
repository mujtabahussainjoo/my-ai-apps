# Authentication

Session-based authentication for the admin dashboard (Phase 2 implementation):

- **Login** — credentials verified against Argon2/bcrypt password hashes;
  session row issued; HTTP-only cookie `shoppilot_session` set.
- **Sessions** — server-side store with TTL (`SESSION_TTL_MINUTES`), revocation
  on logout and password change.
- **CSRF** — double-submit token cookie `shoppilot_csrf`; mutating requests
  must echo it in `X-CSRF-Token`.
- **Password flows** — invitation-based registration for dashboard users,
  password reset via single-use, time-limited tokens.
- **API keys for the chat widget** — public per-store widget keys separate
  from admin sessions (Phase 8).

```mermaid
sequenceDiagram
    participant B as Browser
    participant API as FastAPI
    participant DB as PostgreSQL
    B->>API: POST /api/v1/auth/login (credentials)
    API->>DB: verify hash, create session
    API-->>B: Set-Cookie (HTTP-only) + CSRF cookie
    B->>API: request + cookies (+ X-CSRF-Token on mutations)
    API->>DB: resolve session → principal → tenant/roles
```
