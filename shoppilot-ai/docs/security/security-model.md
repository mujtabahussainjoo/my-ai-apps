# Security Model

## Threat-oriented layers

| Layer | Control |
|---|---|
| Edge | Nginx (TLS termination at LB, security headers, proxy hardening) |
| Transport | HTTPS enforced externally; HSTS at the load balancer |
| Authentication | HTTP-only session cookies, secure + SameSite=Lax, CSRF double-submit |
| Authorization | RBAC roles (Super Admin, Tenant Admin, Developer, Support Agent, Analyst, Read-only) scoped by tenant |
| Tenant isolation | Tenant resolved from authenticated principal; repository-level filters; RLS (Phase 9) |
| Secrets | Encrypted at rest (Fernet), never returned in plaintext, never logged |
| AI abuse | Input guardrails (injection/jailbreak/PII), tool security layer, output filtering |
| Operations | Audit logs, correlation IDs, rate limiting, non-root containers |

## Non-negotiables

1. Client-supplied tenant IDs are never trusted — always derived from the session.
2. Provider API keys: encrypted storage, rotation + deletion, mask-on-read.
3. Logs contain no secrets, raw API keys, or unnecessary customer PII.
4. LLMs can select tools but cannot grant themselves authorization; every
   tool execution passes schema, auth, tenant-ownership and business checks.
5. Development and production configurations are separate; production
   refuses to boot without `APP_SECRET_KEY`/`JWT_SECRET_KEY`.
