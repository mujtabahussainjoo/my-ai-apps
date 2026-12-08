"""Custom tool CRUD + live execution tests (REST + GraphQL)."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import httpx
from httpx import AsyncClient, MockTransport


async def _create(client: AsyncClient, **overrides: Any) -> dict[str, Any]:
    payload = {
        "name": "shopify_recent_orders",
        "title": "Shopify recent orders",
        "description": "List recent Shopify orders for reporting questions.",
        "platform": "shopify",
        "api_kind": "rest",
        "http_method": "GET",
        "endpoint": "/admin/api/2024-01/orders.json?limit={limit}",
        "params": [{"name": "limit", "type": "integer", "required": True, "location": "query"}],
        "auth_mode": "bearer",
        "token": "shpat_testtoken123",
        "base_url": "https://shop.example.com",
        "requires_confirmation": False,
        "timeout_seconds": 5,
        "enabled": True,
    }
    payload.update(overrides)
    return (await client.post("/api/v1/tools/custom", json=payload)).json()


async def test_create_list_update_delete_custom_tool(
    client: AsyncClient, tenant_admin: dict[str, Any]
) -> None:
    created = await _create(client)
    assert created["name"] == "custom_shopify_recent_orders", created

    listed = (await client.get("/api/v1/tools/custom")).json()["tools"]
    assert any(t["id"] == created["id"] for t in listed)

    resp = await client.patch(
        f"/api/v1/tools/custom/{created['id']}",
        json={
            "name": "shopify_recent_orders",
            "title": "Shopify recent orders (v2)",
            "description": "updated",
            "platform": "shopify",
            "api_kind": "rest",
            "http_method": "GET",
            "endpoint": "/admin/api/2024-01/orders.json?limit={limit}",
            "params": [{"name": "limit", "type": "integer", "required": True, "location": "query"}],
            "auth_mode": "bearer",
            "enabled": False,
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["enabled"] is False

    resp = await client.delete(f"/api/v1/tools/custom/{created['id']}")
    assert resp.status_code == 204
    listed = (await client.get("/api/v1/tools/custom")).json()["tools"]
    assert all(t["id"] != created["id"] for t in listed)


async def test_custom_tool_validation_errors(
    client: AsyncClient, tenant_admin: dict[str, Any]
) -> None:
    # Bad name.
    resp = await client.post(
        "/api/v1/tools/custom",
        json={
            "name": "Bad Name!",
            "title": "t",
            "api_kind": "rest",
            "http_method": "GET",
            "endpoint": "/x",
            "auth_mode": "none",
        },
    )
    assert resp.status_code in (400, 422), resp.text
    # GraphQL without query.
    resp = await client.post(
        "/api/v1/tools/custom",
        json={
            "name": "gql_tool",
            "title": "t",
            "api_kind": "graphql",
            "http_method": "POST",
            "endpoint": "/graphql",
            "auth_mode": "none",
        },
    )
    assert resp.status_code in (400, 422)
    # Unbalanced placeholders.
    resp = await client.post(
        "/api/v1/tools/custom",
        json={
            "name": "bad_endpoint",
            "title": "t",
            "api_kind": "rest",
            "http_method": "GET",
            "endpoint": "/orders/{id",
            "auth_mode": "none",
        },
    )
    assert resp.status_code in (400, 422)


async def test_generic_tool_executes_rest(
    client: AsyncClient, tenant_admin: dict[str, Any]
) -> None:
    """The custom tool becomes a live registry tool and performs the HTTP call."""
    created = await _create(client)
    _ = created

    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={"orders": [{"name": "#1001", "total": "9.99"}]})

    from app.ai.tools.base_tool import ToolContext, ToolRegistry
    from app.ai.tools.custom_tool import GenericHttpTool, build_input_model

    transport = MockTransport(handler)
    real_client_cls = httpx.AsyncClient
    with (
        patch(
            "app.ai.tools.custom_tool.GenericHttpTool._resolve_auth",
            return_value=("https://shop.example.com", "shpat_testtoken123"),
        ),
        patch(
            "app.ai.tools.custom_tool.httpx.AsyncClient",
            lambda **kwargs: real_client_cls(transport=transport),
        ),
    ):
        model_row = type(
            "CustomToolRow",
            (),
            {
                "name": "custom_shopify_recent_orders",
                "title": "Shopify recent orders",
                "description": "List recent orders.",
                "platform": "shopify",
                "api_kind": "rest",
                "http_method": "GET",
                "endpoint": "/admin/api/2024-01/orders.json?limit={limit}",
                "graphql_query": None,
                "params": [
                    {"name": "limit", "type": "integer", "required": True, "location": "query"}
                ],
                "auth_mode": "bearer",
                "token_encrypted": None,
                "requires_confirmation": False,
                "timeout_seconds": 5,
                "enabled": True,
            },
        )()
        tool = GenericHttpTool(model_row)  # type: ignore[arg-type]
        registry = ToolRegistry()
        registry.register(tool)
        from unittest.mock import AsyncMock

        ctx = ToolContext(
            db=AsyncMock(),
            tenant_id=__import__("uuid").uuid4(),
            conversation_id=None,
            allowed_tools=None,
        )
        params = build_input_model(model_row)(limit=5)
        result = await registry.execute("custom_shopify_recent_orders", ctx, params.model_dump())

    assert result.ok, result.error_message
    assert calls[0].url.host == "shop.example.com"
    assert calls[0].url.params["limit"] == "5"
    assert calls[0].headers["Authorization"] == "Bearer shpat_testtoken123"
    assert result.data["response"]["orders"]


async def test_custom_tool_allowed_for_all_agents(
    client: AsyncClient, tenant_admin: dict[str, Any]
) -> None:
    """extra_allowed_tools: custom tools are callable from every agent."""
    from app.ai.agents.base_agent import AgentDeps

    deps = AgentDeps(
        db=None,
        llm=None,
        tools=None,
        context=None,
        tenant_id=__import__("uuid").uuid4(),
        conversation_id=__import__("uuid").uuid4(),
        extra_allowed_tools={"custom_shopify_recent_orders"},
    )
    ctx = deps.tool_context({"magento_product_search"})
    assert "custom_shopify_recent_orders" in (ctx.allowed_tools or set())
    assert "magento_product_search" in (ctx.allowed_tools or set())
