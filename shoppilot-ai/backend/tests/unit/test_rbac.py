"""Unit tests for the RBAC permission matrix."""

from __future__ import annotations

from app.core.rbac import PermissionCode, RoleName, role_has


def test_super_admin_has_wildcard() -> None:
    assert role_has(RoleName.SUPER_ADMIN, PermissionCode.PLATFORM_ADMIN)
    assert role_has(RoleName.SUPER_ADMIN, PermissionCode.TICKETS_WRITE)


def test_tenant_admin_has_everything_but_platform_admin() -> None:
    assert role_has(RoleName.TENANT_ADMIN, PermissionCode.STORES_WRITE)
    assert not role_has(RoleName.TENANT_ADMIN, PermissionCode.PLATFORM_ADMIN)


def test_developer_can_write_ai_config() -> None:
    assert role_has(RoleName.DEVELOPER, PermissionCode.PROVIDERS_WRITE)
    assert role_has(RoleName.DEVELOPER, PermissionCode.AGENTS_WRITE)
    assert not role_has(RoleName.DEVELOPER, PermissionCode.TENANTS_WRITE)


def test_support_agent_can_only_write_tickets() -> None:
    assert role_has(RoleName.SUPPORT_AGENT, PermissionCode.TICKETS_WRITE)
    assert not role_has(RoleName.SUPPORT_AGENT, PermissionCode.STORES_WRITE)


def test_analyst_and_read_only_are_read_only() -> None:
    for role in (RoleName.ANALYST, RoleName.READ_ONLY):
        assert role_has(role, PermissionCode.ANALYTICS_READ)
        assert not role_has(role, PermissionCode.MODELS_WRITE)


def test_denies_unknown_role() -> None:  # type: ignore[reportUnusedFunction]
    assert not role_has("unknown", PermissionCode.STORES_READ)  # type: ignore[arg-type]
