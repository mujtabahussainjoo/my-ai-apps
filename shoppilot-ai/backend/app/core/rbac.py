"""Role definitions and permission matrix (deny-by-default)."""

from __future__ import annotations

from enum import StrEnum
from typing import Final


class RoleName(StrEnum):
    """Platform roles (master spec §14)."""

    SUPER_ADMIN = "super_admin"
    TENANT_ADMIN = "tenant_admin"
    DEVELOPER = "developer"
    SUPPORT_AGENT = "support_agent"
    ANALYST = "analyst"
    READ_ONLY = "read_only"


class PermissionCode(StrEnum):
    """Atomic capability codes used by the authorization dependency."""

    # Tenants / stores
    TENANTS_READ = "tenants:read"
    TENANTS_WRITE = "tenants:write"
    STORES_READ = "stores:read"
    STORES_WRITE = "stores:write"
    # AI configuration
    PROVIDERS_READ = "providers:read"
    PROVIDERS_WRITE = "providers:write"
    MODELS_READ = "models:read"
    MODELS_WRITE = "models:write"
    AGENTS_READ = "agents:read"
    AGENTS_WRITE = "agents:write"
    PROMPTS_READ = "prompts:read"
    PROMPTS_WRITE = "prompts:write"
    GUARDRAILS_READ = "guardrails:read"
    GUARDRAILS_WRITE = "guardrails:write"
    KNOWLEDGE_READ = "knowledge:read"
    KNOWLEDGE_WRITE = "knowledge:write"
    # Operations
    CONVERSATIONS_READ = "conversations:read"
    CONVERSATIONS_WRITE = "conversations:write"
    TICKETS_READ = "tickets:read"
    TICKETS_WRITE = "tickets:write"
    EVALUATIONS_READ = "evaluations:read"
    EVALUATIONS_WRITE = "evaluations:write"
    FINETUNING_READ = "finetuning:read"
    FINETUNING_WRITE = "finetuning:write"
    ANALYTICS_READ = "analytics:read"
    LOGS_READ = "logs:read"
    LOGS_WRITE = "logs:write"
    # Platform-level
    PLATFORM_ADMIN = "platform:admin"


_READ_CAPS: Final[frozenset[PermissionCode]] = frozenset(
    {
        PermissionCode.TENANTS_READ,
        PermissionCode.STORES_READ,
        PermissionCode.PROVIDERS_READ,
        PermissionCode.MODELS_READ,
        PermissionCode.AGENTS_READ,
        PermissionCode.PROMPTS_READ,
        PermissionCode.GUARDRAILS_READ,
        PermissionCode.KNOWLEDGE_READ,
        PermissionCode.CONVERSATIONS_READ,
        PermissionCode.TICKETS_READ,
        PermissionCode.EVALUATIONS_READ,
        PermissionCode.ANALYTICS_READ,
        PermissionCode.LOGS_READ,
    }
)

# role -> capabilities
ROLE_PERMISSIONS: Final[dict[RoleName, frozenset[str | PermissionCode]]] = {
    RoleName.SUPER_ADMIN: frozenset(PermissionCode) | {"*"},
    RoleName.TENANT_ADMIN: frozenset(PermissionCode) - {PermissionCode.PLATFORM_ADMIN},
    RoleName.DEVELOPER: _READ_CAPS
    | {
        PermissionCode.PROVIDERS_WRITE,
        PermissionCode.MODELS_WRITE,
        PermissionCode.AGENTS_WRITE,
        PermissionCode.PROMPTS_WRITE,
        PermissionCode.GUARDRAILS_WRITE,
        PermissionCode.KNOWLEDGE_WRITE,
        PermissionCode.EVALUATIONS_WRITE,
    },
    RoleName.SUPPORT_AGENT: _READ_CAPS
    | {
        PermissionCode.TICKETS_WRITE,
        PermissionCode.CONVERSATIONS_READ,
    },
    RoleName.ANALYST: _READ_CAPS,
    RoleName.READ_ONLY: _READ_CAPS,
}

ALL_PERMISSION_CODES: Final[tuple[PermissionCode, ...]] = tuple(PermissionCode)


def role_has(role: RoleName, permission: PermissionCode) -> bool:
    """True when *role* grants *permission* (deny-by-default)."""
    caps = ROLE_PERMISSIONS.get(role)
    if caps is None:
        return False
    return "*" in caps or permission.value in {
        c.value if isinstance(c, PermissionCode) else c for c in caps
    }
