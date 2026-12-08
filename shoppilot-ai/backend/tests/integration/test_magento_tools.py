"""End-to-end tool tests with a mocked Magento HTTP backend + real DB store rows.

Covers: store resolution (encrypted credentials), ownership, security-layer
gating, structured degradation when no integration is configured.
"""

from __future__ import annotations

import uuid
from typing import Any

import respx
from httpx import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.tools.base_tool import ToolContext
from app.ai.tools.registry import build_default_registry
from app.core.exceptions import ConfigurationError
from app.core.security import SecretCipher
from database.models import Store, StoreIntegration

MAGENTO_BASE = "https://magento.test"
ORDER = {
    "entity_id": 7,
    "increment_id": "000000007",
    "status": "processing",
    "state": "new",
    "grand_total": 59.99,
    "order_currency_code": "USD",
    "created_at": "2026-12-01T10:00:00Z",
    "customer_id": 3,
    "can_cancel": True,
    "items": [
        {"sku": "MUG", "name": "Mug", "qty_ordered": 1, "price": 59.99, "product_type": "simple"}
    ],
}


async def _seed_store_with_integration(session: AsyncSession, tenant_id: uuid.UUID) -> Store:
    """Store + encrypted integration credentials."""
    store = Store(
        tenant_id=tenant_id,
        name="Test Magento",
        platform="magento",
        base_url=MAGENTO_BASE,
        is_default=True,
        is_active=True,
    )
    session.add(store)
    await session.flush()
    session.add(
        StoreIntegration(
            store_id=store.id,
            integration_type="magento_rest",
            api_base_url=MAGENTO_BASE,
            credentials_encrypted=SecretCipher().encrypt("test-token"),
            is_connected=True,
        )
    )
    await session.flush()
    return store


@respx.mock
async def test_order_get_tool_via_security_layer(session_factory: Any) -> None:
    """Full path: tool → security layer → adapter → mocked Magento."""
    # entity-id path (000000007 is digits) 404s → increment-id search matches
    respx.get(f"{MAGENTO_BASE}/rest/V1/orders/000000007").mock(
        return_value=Response(404, json={"message": "nope"})
    )
    respx.get(f"{MAGENTO_BASE}/rest/V1/orders").mock(
        return_value=Response(200, json={"items": [ORDER]})
    )
    async with session_factory() as session, session.begin():
        tenant_id = uuid.uuid4()
        await _seed_store_with_integration(session, tenant_id)
        registry = build_default_registry()
        ctx = ToolContext(
            db=session,
            tenant_id=tenant_id,
            conversation_id=None,
            allowed_tools={"magento_order_get"},
        )
        result = await registry.execute("magento_order_get", ctx, {"order_id": "000000007"})
        assert result.ok, result.error_message
        assert result.data["order"]["id"] == "000000007"
        assert result.data["order"]["status"] == "processing"


async def test_order_tool_degrades_without_integration(session_factory: Any) -> None:
    """No store configured → structured configuration error, never fake data."""
    async with session_factory() as session, session.begin():
        registry = build_default_registry()
        ctx = ToolContext(
            db=session,
            tenant_id=uuid.uuid4(),
            conversation_id=None,
            allowed_tools={"magento_order_get"},
        )
        result = await registry.execute("magento_order_get", ctx, {"order_id": "1"})
        assert not result.ok
        assert result.error_code == "configuration_error"


@respx.mock
async def test_cancel_requires_confirmation(session_factory: Any) -> None:
    """Cancellation without confirmation never reaches Magento."""
    respx.post(f"{MAGENTO_BASE}/rest/V1/orders/7/cancel").mock(
        return_value=Response(500, text="must never be called")
    )
    async with session_factory() as session, session.begin():
        tenant_id = uuid.uuid4()
        await _seed_store_with_integration(session, tenant_id)
        registry = build_default_registry()
        ctx = ToolContext(
            db=session,
            tenant_id=tenant_id,
            conversation_id=None,
            allowed_tools={"magento_order_cancel"},
        )
        result = await registry.execute("magento_order_cancel", ctx, {"order_id": "7"})
        assert result.error_code == "confirmation_required"

        # Confirmed → Magento refuses (canceled state not cancellable here).
        respx.post(f"{MAGENTO_BASE}/rest/V1/orders/7/cancel").mock(
            return_value=Response(200, json=False)
        )
        ctx.confirmed_actions = {"magento_order_cancel"}
        result = await registry.execute("magento_order_cancel", ctx, {"order_id": "7"})
        assert not result.ok
        assert "refused" in (result.error_message or "")


@respx.mock
async def test_product_search_tool(session_factory: Any) -> None:
    respx.get(f"{MAGENTO_BASE}/rest/V1/products").mock(
        return_value=Response(
            200,
            json={
                "items": [
                    {
                        "sku": "MUG",
                        "name": "Coffee Mug",
                        "price": 19.99,
                        "status": 1,
                        "extension_attributes": {"stock_items": [{"qty": 4, "is_in_stock": True}]},
                    }
                ]
            },
        )
    )
    async with session_factory() as session, session.begin():
        tenant_id = uuid.uuid4()
        await _seed_store_with_integration(session, tenant_id)
        registry = build_default_registry()
        ctx = ToolContext(
            db=session,
            tenant_id=tenant_id,
            conversation_id=None,
            allowed_tools={"magento_product_search"},
        )
        result = await registry.execute("magento_product_search", ctx, {"query": "mug"})
        assert result.ok
        assert result.data["products"][0]["name"] == "Coffee Mug"


async def test_cross_tenant_store_is_refused(session_factory: Any) -> None:
    """A store of another tenant cannot be reached via tools."""
    async with session_factory() as session, session.begin():
        other_tenant = uuid.uuid4()
        store = Store(
            tenant_id=other_tenant,
            name="Other Store",
            platform="magento",
            base_url=MAGENTO_BASE,
            is_default=True,
        )
        session.add(store)
        await session.flush()
        session.add(
            StoreIntegration(
                store_id=store.id,
                integration_type="magento_rest",
                api_base_url=MAGENTO_BASE,
                credentials_encrypted=SecretCipher().encrypt("t"),
                is_connected=True,
            )
        )
        registry = build_default_registry()
        ctx = ToolContext(
            db=session,
            tenant_id=uuid.uuid4(),  # different tenant
            conversation_id=None,
            allowed_tools={"magento_order_get"},
        )
        # Default-store resolution only considers the caller's tenant.
        result = await registry.execute("magento_order_get", ctx, {"order_id": "1"})
        assert not result.ok
        assert result.error_code == "configuration_error"


def test_unsupported_platform_raises() -> None:
    import pytest

    from app.core.security import SecretCipher
    from app.integrations.ecommerce import CommerceAdapterFactory

    factory = CommerceAdapterFactory()
    store = Store(platform="shopify", name="S", base_url="https://x")
    integration = StoreIntegration(
        store_id=uuid.uuid4(),
        integration_type="shopify",
        credentials_encrypted=SecretCipher().encrypt("token"),
    )
    with pytest.raises(ConfigurationError, match="not implemented"):
        factory.create(store, integration)


@respx.mock
async def test_order_list_tool_by_email(session_factory: Any) -> None:
    """Email-scoped listing goes through the security layer to Magento."""
    route = respx.get(f"{MAGENTO_BASE}/rest/V1/orders").mock(
        return_value=Response(200, json={"items": [ORDER]})
    )
    async with session_factory() as session, session.begin():
        tenant_id = uuid.uuid4()
        await _seed_store_with_integration(session, tenant_id)
        registry = build_default_registry()
        ctx = ToolContext(
            db=session,
            tenant_id=tenant_id,
            conversation_id=None,
            allowed_tools={"magento_order_list"},
        )
        result = await registry.execute(
            "magento_order_list", ctx, {"customer_email": "guest@example.io"}
        )
        assert result.ok, result.error_message
        assert result.data["count"] == 1
        assert "customer_email" in str(route.calls.last.request.url)


@respx.mock
async def test_order_list_tool_without_identity_returns_nothing(session_factory: Any) -> None:
    """No customer id/email → zero orders, Magento never contacted."""
    route = respx.get(f"{MAGENTO_BASE}/rest/V1/orders").mock(
        return_value=Response(200, json={"items": [ORDER]})
    )
    async with session_factory() as session, session.begin():
        tenant_id = uuid.uuid4()
        await _seed_store_with_integration(session, tenant_id)
        registry = build_default_registry()
        ctx = ToolContext(
            db=session,
            tenant_id=tenant_id,
            conversation_id=None,
            allowed_tools={"magento_order_list"},
        )
        result = await registry.execute("magento_order_list", ctx, {"limit": 5})
        assert result.ok and result.data["count"] == 0
        assert not route.called


@respx.mock
async def test_guest_order_privacy_then_logged_in_lookup(session_factory: Any) -> None:
    """Guest → privacy notice. Logged-in account → own orders only."""
    respx.get(f"{MAGENTO_BASE}/rest/V1/orders").mock(
        return_value=Response(200, json={"items": [ORDER]})
    )
    async with session_factory() as session, session.begin():
        tenant_id = uuid.uuid4()
        await _seed_store_with_integration(session, tenant_id)
        from app.services.chat_service import ChatService

        service = ChatService(session)

        # Guest (no logged-in account) → privacy notice, never order data.
        guest = await service.run_turn(
            tenant_id=tenant_id,
            session_id="order-privacy-1",
            message="Where is my order?",
        )
        assert guest["tool_results"] == []
        assert "privacy and security reasons" in guest["response"]
        labels = [s["label"] for s in guest["suggestions"]]
        assert "Create support ticket" in labels
        assert any(s["intent"] == "login" for s in guest["suggestions"])

        # Even a volunteered email must not unlock order data for guests.
        still_guest = await service.run_turn(
            tenant_id=tenant_id,
            session_id="order-privacy-1",
            message="Here are my details",
            details={"name": "Mujtaba", "email": "guest@example.io"},
        )
        assert still_guest["tool_results"] == []  # privacy gate holds

        # Logged-in customer → orders listed for their own account.
        logged_in = await service.run_turn(
            tenant_id=tenant_id,
            session_id="order-privacy-2",
            message="Where is my order?",
            customer_id="42",
        )
        assert logged_in["tool_results"] and logged_in["tool_results"][0]["ok"]
        assert logged_in["tool_results"][0]["data"]["count"] == 1


async def test_support_ticket_guest_collects_contact_details(session_factory: Any) -> None:
    """Support flow: form ask → 'what are the details?' re-ask → ticket."""
    async with session_factory() as session, session.begin():
        tenant_id = uuid.uuid4()
        await _seed_store_with_integration(session, tenant_id)
        from app.services.chat_service import ChatService

        service = ChatService(session)

        first = await service.run_turn(
            tenant_id=tenant_id,
            session_id="support-flow-1",
            message="This is broken, I need a support ticket",
        )
        assert [f["key"] for f in first["required_details"]] == ["name", "email"]

        inquiry = await service.run_turn(
            tenant_id=tenant_id,
            session_id="support-flow-1",
            message="What are the details?",
        )
        assert inquiry["intent_method"] == "override"
        assert [f["key"] for f in inquiry["required_details"]] == ["name", "email"]

        # Non-inquiry small talk is NOT hijacked by the pending form.
        other = await service.run_turn(
            tenant_id=tenant_id,
            session_id="support-flow-1",
            message="How much does shipping cost?",
        )
        assert other["intent_method"] != "override"

        done = await service.run_turn(
            tenant_id=tenant_id,
            session_id="support-flow-1",
            message="Here are my details",
            details={"name": "Mujtaba", "email": "guest@example.io"},
        )
        assert done["intent"] == "support"
        assert done["tool_results"] and done["tool_results"][0]["ok"]
        assert done["tool_results"][0]["data"].get("ticket_id")
