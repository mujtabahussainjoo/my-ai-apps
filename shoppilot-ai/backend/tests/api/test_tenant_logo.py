"""API tests for tenant logo upload/serve/remove (Settings → Branding)."""

from __future__ import annotations

from typing import Any

from httpx import AsyncClient

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


async def _login(client: AsyncClient, email: str, password: str) -> dict[str, str]:
    """Login; persist the session cookies on the client."""
    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    client.cookies.update(resp.cookies)
    return dict(resp.cookies)


async def test_logo_upload_serve_and_delete(
    client: AsyncClient, _platform_admin: Any, tenant_admin: dict[str, Any]
) -> None:
    tenant_id = tenant_admin["id"]
    cookies = await _login(client, "ai@aico.io", "aico-secret-1")

    # Initially no logo.
    resp = await client.get(f"/api/v1/tenants/{tenant_id}/logo", cookies=cookies)
    assert resp.status_code == 404

    # Upload a PNG.
    payload = PNG_MAGIC + b"\x00" * 16
    resp = await client.put(
        f"/api/v1/tenants/{tenant_id}/logo",
        cookies=cookies,
        files={"file": ("logo.png", payload, "image/png")},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["logo_url"] is not None
    assert body["logo_url"].startswith(f"/api/v1/tenants/{tenant_id}/logo?v=")

    # Serve it back.
    resp = await client.get(f"/api/v1/tenants/{tenant_id}/logo", cookies=cookies)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("image/png")
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.content == payload

    # Replacing the logo keeps exactly one stored file.
    jpeg = b"\xff\xd8\xff\x00" + b"\x00" * 12
    resp = await client.put(
        f"/api/v1/tenants/{tenant_id}/logo",
        cookies=cookies,
        files={"file": ("logo.jpg", jpeg, "image/jpeg")},
    )
    assert resp.status_code == 200
    resp = await client.get(f"/api/v1/tenants/{tenant_id}/logo", cookies=cookies)
    assert resp.headers["content-type"].startswith("image/jpeg")
    assert resp.content == jpeg

    # Delete resets to the default branding.
    resp = await client.delete(f"/api/v1/tenants/{tenant_id}/logo", cookies=cookies)
    assert resp.status_code == 200
    assert resp.json()["logo_url"] is None
    resp = await client.get(f"/api/v1/tenants/{tenant_id}/logo", cookies=cookies)
    assert resp.status_code == 404


async def test_logo_rejects_non_image(
    client: AsyncClient, _platform_admin: Any, tenant_admin: dict[str, Any]
) -> None:
    tenant_id = tenant_admin["id"]
    cookies = await _login(client, "ai@aico.io", "aico-secret-1")
    resp = await client.put(
        f"/api/v1/tenants/{tenant_id}/logo",
        cookies=cookies,
        files={"file": ("evil.svg", b"<svg onload=alert(1)>", "image/svg+xml")},
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "validation_error"


async def test_logo_is_tenant_scoped(
    client: AsyncClient, _platform_admin: Any, tenant_admin: dict[str, Any]
) -> None:
    cookies = await _login(client, "admin@platform.io", "admin-secret-1")
    resp = await client.post(
        "/api/v1/tenants",
        cookies=cookies,
        json={
            "name": "Other Co",
            "admin_email": "admin@otherco.io",
            "admin_password": "other-secret-1",
            "admin_full_name": "Other Admin",
        },
    )
    assert resp.status_code == 201

    # The other tenant's admin cannot touch AI Co's logo.
    other_cookies = await _login(client, "admin@otherco.io", "other-secret-1")
    resp = await client.put(
        f"/api/v1/tenants/{tenant_admin['id']}/logo",
        cookies=other_cookies,
        files={"file": ("logo.png", PNG_MAGIC, "image/png")},
    )
    assert resp.status_code == 403
    resp = await client.get(f"/api/v1/tenants/{tenant_admin['id']}/logo", cookies=other_cookies)
    assert resp.status_code == 403


async def test_logo_requires_authentication(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/tenants/00000000-0000-0000-0000-000000000000/logo")
    assert resp.status_code == 401
