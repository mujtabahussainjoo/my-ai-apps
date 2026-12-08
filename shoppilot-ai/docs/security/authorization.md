# Authorization

RBAC with tenant scoping.

## Roles

| Role | Capabilities |
|---|---|
| Super Admin | All tenants, platform configuration, role management |
| Tenant Admin | Everything within own tenant |
| Developer | Models, agents, prompts, KB, evaluations (within tenant) |
| Support Agent | Conversations, tickets, escalations (within tenant) |
| Analyst | Analytics, logs, evaluations — read-only |
| Read-only User | Read-only within tenant |

## Enforcement points

1. API dependency (`require_role(...)`) on every protected route.
2. GraphQL field-level checks reusing the same role predicates.
3. Repository tenant filters derived from the principal (never the payload).
4. Tool authorization inside the tool security layer for AI-driven actions.

Deny-by-default: unlisted capabilities are refused, not assumed.
