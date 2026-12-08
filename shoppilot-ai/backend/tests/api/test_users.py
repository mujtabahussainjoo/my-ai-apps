"""Settings → Admin users: tenant-scoped user list + invite."""

from __future__ import annotations

from typing import Any

from httpx import AsyncClient


async def test_tenant_admin_lists_and_invites_users(
    client: AsyncClient, tenant_admin: dict[str, Any]
) -> None:
    resp = await client.get("/api/v1/users")
    assert resp.status_code == 200, resp.text
    before = resp.json()["total"]

    resp = await client.post(
        "/api/v1/users",
        json={
            "email": "new-admin@tenant-io.example",
            "password": "strong-pass-1",
            "full_name": "New Admin",
            "roles": ["tenant_admin"],
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["email"] == "new-admin@tenant-io.example"
    assert body["roles"] == ["tenant_admin"]
    assert body["is_platform_admin"] is False

    resp = await client.get("/api/v1/users")
    assert resp.json()["total"] == before + 1

    # Duplicate email rejected.
    resp = await client.post(
        "/api/v1/users",
        json={
            "email": "new-admin@tenant-io.example",
            "password": "strong-pass-1",
            "full_name": "Dup",
            "roles": ["read_only"],
        },
    )
    assert resp.status_code in (400, 403, 409)


async def test_tenant_admin_cannot_create_super_admin(
    client: AsyncClient, tenant_admin: dict[str, Any]
) -> None:
    resp = await client.post(
        "/api/v1/users",
        json={
            "email": "sneaky@tenant-io.example",
            "password": "strong-pass-1",
            "full_name": "Sneaky",
            "roles": ["super_admin"],
        },
    )
    assert resp.status_code == 403

    resp = await client.post(
        "/api/v1/users",
        json={
            "email": "sneaky2@tenant-io.example",
            "password": "strong-pass-1",
            "full_name": "Sneaky",
            "roles": ["read_only"],
            "is_platform_admin": True,
        },
    )
    assert resp.status_code == 403


async def test_unknown_role_rejected(client: AsyncClient, tenant_admin: dict[str, Any]) -> None:
    resp = await client.post(
        "/api/v1/users",
        json={
            "email": "ghost@tenant-io.example",
            "password": "strong-pass-1",
            "full_name": "Ghost",
            "roles": ["wizard"],
        },
    )
    assert resp.status_code == 403


async def test_unauthenticated_invite_is_rejected(client: AsyncClient) -> None:
    """The permission gate applies — anonymous callers can't invite users."""
    resp = await client.post(
        "/api/v1/users",
        json={"email": "x@y-io.example", "password": "strong-pass-1", "full_name": "X"},
    )
    assert resp.status_code in (401, 403)
