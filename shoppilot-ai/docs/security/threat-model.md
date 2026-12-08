# Threat Model (STRIDE summary)

| Threat | Vector | Mitigation |
|---|---|---|
| Prompt injection / jailbreak | customer messages | input guardrails, tool allowlists, defense in depth (§guardrails) |
| Cross-tenant data leakage | forged tenant context | principal-derived tenant, repository filters, RLS (Phase 9), tests with cross-tenant probes |
| Secret exfiltration | API responses, logs, browser | encrypted-at-rest, mask-on-read, log scrubbing, no client-side secrets |
| Unauthorized tool execution | LLM misuse | tool registry authorization, ownership validation, confirmation gates |
| Session theft | XSS / token replay | HTTP-only cookies, CSRF tokens, CSP headers, short TTL, revocation |
| Enumeration / abuse | unauthenticated endpoints | rate limiting, RBAC deny-by-default, audit logs |
| Supply chain | dependencies | pinned versions, CI security checks (Phase 9: pip-audit, npm audit) |
| Insider misconfig | admin actions | audit logging, versioned configuration, rollback |
