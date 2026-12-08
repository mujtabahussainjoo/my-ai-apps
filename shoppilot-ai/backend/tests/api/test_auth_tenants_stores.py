"""API tests for auth, tenants and stores (session cookie flows)."""

from __future__ import annotations

from typing import Any

from httpx import AsyncClient


async def _login(client: AsyncClient, email: str, password: str) -> dict[str, str]:
    """Login; persist the session cookies on the client and return them."""
    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    client.cookies.update(resp.cookies)
    return dict(resp.cookies)


async def test_login_logout_flow(client: AsyncClient, _platform_admin: Any, app: Any) -> None:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@platform.io", "password": "admin-secret-1"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["email"] == "admin@platform.io"
    assert body["is_platform_admin"] is True
    cookies = resp.cookies

    # /me with the session cookie
    resp = await client.get("/api/v1/auth/me", cookies=cookies)
    assert resp.status_code == 200
    assert resp.json()["email"] == "admin@platform.io"

    # logout revokes the session
    csrf = client.cookies.get("shoppilot_csrf", "")
    resp = await client.post("/api/v1/auth/logout", cookies=cookies, headers={"X-CSRF-Token": csrf})
    assert resp.status_code == 204
    resp = await client.get("/api/v1/auth/me", cookies=cookies)
    assert resp.status_code == 401


async def test_login_wrong_password(client: AsyncClient, _platform_admin: Any) -> None:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@platform.io", "password": "wrong-password"},
    )
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "authentication_error"


async def test_me_requires_session(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/auth/me")
    assert resp.status_code == 401


async def test_create_and_list_tenants(client: AsyncClient, _platform_admin: Any) -> None:
    cookies = await _login(client, "admin@platform.io", "admin-secret-1")
    resp = await client.post(
        "/api/v1/tenants",
        cookies=cookies,
        json={"name": "Acme Retail"},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["slug"] == "acme-retail"

    resp = await client.get("/api/v1/tenants", cookies=cookies)
    assert resp.status_code == 200
    assert resp.json()["total"] >= 1

    # duplicate slug conflicts
    resp = await client.post("/api/v1/tenants", cookies=cookies, json={"name": "Acme Retail"})
    assert resp.status_code == 409


async def test_tenant_create_requires_platform_admin(
    client: AsyncClient, _platform_admin: Any, app: Any
) -> None:
    # Seed a tenant-scoped admin through the platform admin.
    cookies = await _login(client, "admin@platform.io", "admin-secret-1")
    resp = await client.post(
        "/api/v1/tenants",
        cookies=cookies,
        json={
            "name": "Beta Mart",
            "admin_email": "admin@betamart.io",
            "admin_password": "betamart-secret-1",
            "admin_full_name": "Beta Admin",
        },
    )
    assert resp.status_code == 201

    tenant_admin_cookies = await _login(client, "admin@betamart.io", "betamart-secret-1")
    resp = await client.post(
        "/api/v1/tenants", cookies=tenant_admin_cookies, json={"name": "Evil Tenant"}
    )
    assert resp.status_code == 403


async def test_store_crud_with_tenant_isolation(client: AsyncClient, _platform_admin: Any) -> None:
    # Platform admin creates a tenant with its admin user.
    cookies = await _login(client, "admin@platform.io", "admin-secret-1")
    resp = await client.post(
        "/api/v1/tenants",
        cookies=cookies,
        json={
            "name": "Gamma Stores",
            "admin_email": "admin@gammastores.io",
            "admin_password": "gamma-secret-1",
            "admin_full_name": "Gamma Admin",
        },
    )
    # Second tenant for isolation tests.
    await client.post(
        "/api/v1/tenants",
        cookies=cookies,
        json={
            "name": "Delta Stores",
            "admin_email": "admin@deltastores.io",
            "admin_password": "delta-secret-1",
            "admin_full_name": "Delta Admin",
        },
    )

    gamma_cookies = await _login(client, "admin@gammastores.io", "gamma-secret-1")
    delta_cookies = await _login(client, "admin@deltastores.io", "delta-secret-1")

    # Gamma creates a store.
    resp = await client.post(
        "/api/v1/stores",
        cookies=gamma_cookies,
        json={"name": "Main Store", "base_url": "https://magento.example.com"},
    )
    assert resp.status_code == 201, resp.text
    store_id = resp.json()["id"]

    # Delta cannot see Gamma's store.
    resp = await client.get(f"/api/v1/stores/{store_id}", cookies=delta_cookies)
    assert resp.status_code == 403

    # Delta's list is empty.
    resp = await client.get("/api/v1/stores", cookies=delta_cookies)
    assert resp.json()["total"] == 0

    # Platform admin has no tenant context for stores.
    resp = await client.post(
        "/api/v1/stores",
        cookies=cookies,
        json={"name": "Orphan", "base_url": "https://x.example.com"},
    )
    assert resp.status_code == 403

    # Gamma updates and deletes its store.
    resp = await client.patch(
        f"/api/v1/stores/{store_id}",
        cookies=gamma_cookies,
        json={"name": "Renamed Store", "is_default": True},
    )
    assert resp.status_code == 200
    assert resp.json()["is_default"] is True

    resp = await client.delete(f"/api/v1/stores/{store_id}", cookies=gamma_cookies)
    assert resp.status_code == 204
    resp = await client.get("/api/v1/stores", cookies=gamma_cookies)
    assert resp.json()["total"] == 0


async def test_unauthenticated_store_list(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/stores")
    assert resp.status_code == 401
