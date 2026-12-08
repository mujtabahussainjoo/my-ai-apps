"""Tool settings API + registry filtering tests."""

from __future__ import annotations

from typing import Any

from httpx import AsyncClient


async def test_list_and_toggle_tool(client: AsyncClient, tenant_admin: dict[str, Any]) -> None:
    resp = await client.get("/api/v1/tools/settings")
    assert resp.status_code == 200, resp.text
    tools = resp.json()["tools"]
    assert len(tools) >= 12
    search = next(t for t in tools if t["name"] == "magento_product_search")
    assert search["enabled"] is True
    assert search["rest_endpoints"], "Magento tools must expose their REST endpoints"

    resp = await client.put(
        "/api/v1/tools/settings/magento_product_search", json={"enabled": False}
    )
    assert resp.status_code == 200
    assert resp.json()["enabled"] is False

    resp = await client.get("/api/v1/tools/settings")
    search = next(t for t in resp.json()["tools"] if t["name"] == "magento_product_search")
    assert search["enabled"] is False

    # Re-enable for other tests.
    await client.put("/api/v1/tools/settings/magento_product_search", json={"enabled": True})


async def test_unknown_tool_404(client: AsyncClient, tenant_admin: dict[str, Any]) -> None:
    resp = await client.put("/api/v1/tools/settings/nope", json={"enabled": False})
    assert resp.status_code == 404
