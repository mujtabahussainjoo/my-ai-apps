"""Magento adapter tests via a mocked HTTP transport (no real store needed)."""

from __future__ import annotations

from typing import Any

import pytest
import respx
from httpx import Response

from app.integrations.ecommerce.base import IntegrationError
from app.integrations.ecommerce.magento import MagentoAdapter

BASE = "https://magento.example.com"

ORDER = {
    "entity_id": 42,
    "increment_id": "000000042",
    "status": "processing",
    "state": "new",
    "grand_total": 149.98,
    "order_currency_code": "USD",
    "created_at": "2026-12-01T10:00:00Z",
    "customer_id": 7,
    "can_cancel": True,
    "total_refunded": 0,
    "items": [
        {
            "sku": "TSHIRT-RED",
            "name": "T-Shirt Red",
            "qty_ordered": 2,
            "price": 49.99,
            "product_type": "simple",
        },
        {
            "sku": "TSHIRT-RED-CFG",
            "name": "Configurable",
            "qty_ordered": 2,
            "price": 49.99,
            "product_type": "configurable",
        },
    ],
}

PRODUCT = {
    "sku": "TSHIRT-RED",
    "name": "T-Shirt Red",
    "price": 49.99,
    "status": 1,
    "extension_attributes": {"stock_items": [{"qty": 12, "is_in_stock": True}]},
    "custom_attributes": [{"attribute_code": "color", "value": "red"}],
}


@pytest.fixture()
async def adapter() -> Any:
    """Adapter bound to a respx-mocked transport."""
    adapter = MagentoAdapter(base_url=BASE, access_token="test-token")
    yield adapter
    await adapter.close()


@respx.mock
async def test_get_order_by_increment_id(adapter: Any) -> None:
    # Entity-id path 404s, then the increment-id search matches.
    respx.get(f"{BASE}/rest/V1/orders/000000042").mock(
        return_value=Response(404, json={"message": "nope"})
    )
    respx.get(f"{BASE}/rest/V1/orders").mock(return_value=Response(200, json={"items": [ORDER]}))
    order = await adapter.get_order("000000042")
    assert order.increment_id == "000000042"
    assert order.status == "processing"
    assert order.can_cancel is True
    assert len(order.items) == 1  # configurable line filtered out


@respx.mock
async def test_get_order_by_entity_id(adapter: Any) -> None:
    respx.get(f"{BASE}/rest/V1/orders/42").mock(return_value=Response(200, json=ORDER))
    order = await adapter.get_order("42")
    assert order.id == "42"


@respx.mock
async def test_order_not_found(adapter: Any) -> None:
    respx.get(f"{BASE}/rest/V1/orders/000000999").mock(
        return_value=Response(404, json={"message": "nope"})
    )
    respx.get(f"{BASE}/rest/V1/orders").mock(return_value=Response(200, json={"items": []}))
    with pytest.raises(IntegrationError, match="Order not found"):
        await adapter.get_order("000000999")


@respx.mock
async def test_auth_failure_normalized(adapter: Any) -> None:
    respx.get(f"{BASE}/rest/V1/orders/42").mock(
        return_value=Response(401, json={"message": "invalid token"})
    )
    respx.get(
        f"{BASE}/rest/V1/orders"
        "?searchCriteria[filter_groups][0][filters][0][field]=increment_id"
        "&searchCriteria[filter_groups][0][filters][0][value]=42"
        "&searchCriteria[pageSize]=1"
    ).mock(return_value=Response(200, json={"items": []}))
    with pytest.raises(IntegrationError, match="Authentication failed"):
        await adapter.get_order("42")


@respx.mock
async def test_cancel_order(adapter: Any) -> None:
    respx.post(f"{BASE}/rest/V1/orders/42/cancel").mock(return_value=Response(200, json=True))
    respx.get(f"{BASE}/rest/V1/orders/42").mock(
        return_value=Response(200, json={**ORDER, "status": "canceled"})
    )
    order = await adapter.cancel_order("42", reason="customer request")
    assert order.status == "canceled"


@respx.mock
async def test_cancel_refused(adapter: Any) -> None:
    respx.post(f"{BASE}/rest/V1/orders/42/cancel").mock(return_value=Response(200, json=False))
    with pytest.raises(IntegrationError, match="refused"):
        await adapter.cancel_order("42")


@respx.mock
async def test_search_products(adapter: Any) -> None:
    respx.get(f"{BASE}/rest/V1/products").mock(
        return_value=Response(200, json={"items": [PRODUCT]})
    )
    products = await adapter.search_products(query="tshirt", price_max=100, limit=5)
    assert len(products) == 1
    assert products[0].sku == "TSHIRT-RED"
    assert products[0].is_in_stock is True
    assert products[0].stock_qty == 12.0


@respx.mock
async def test_refund(adapter: Any) -> None:
    respx.post(f"{BASE}/rest/V1/order/42/refund").mock(
        return_value=Response(200, json={"creditmemo_id": 9})
    )
    result = await adapter.create_refund("42")
    assert result["refunded"] is True
    assert result["result"]["creditmemo_id"] == 9


@respx.mock
async def test_store_config(adapter: Any) -> None:
    respx.get(f"{BASE}/rest/V1/store/storeConfigs").mock(
        return_value=Response(
            200,
            json=[
                {
                    "id": 1,
                    "code": "default",
                    "name": "Main",
                    "locale": "en_US",
                    "base_currency_code": "USD",
                }
            ],
        )
    )
    config = await adapter.store_config()
    assert config[0]["code"] == "default"


@respx.mock
async def test_health_check(adapter: Any) -> None:
    respx.get(f"{BASE}/rest/V1/store/storeConfigs").mock(return_value=Response(200, json=[]))
    assert await adapter.health_check() is True
    respx.get(f"{BASE}/rest/V1/store/storeConfigs").mock(
        return_value=Response(500, json={"message": "boom"})
    )
    assert await adapter.health_check() is False


@respx.mock
async def test_list_orders_filters_by_email(adapter: Any) -> None:
    """Guest order lookup filters on customer_email (URL-encoded)."""
    route = respx.get(f"{BASE}/rest/V1/orders").mock(
        return_value=Response(200, json={"items": [ORDER]})
    )
    orders = await adapter.list_orders(email="guest@example.io", limit=3)
    assert len(orders) == 1
    url = str(route.calls.last.request.url)
    assert "customer_email" in url
    assert "guest%40example.io" in url
    assert "pageSize" in url and "3" in url


@respx.mock
async def test_list_orders_requires_identity(adapter: Any) -> None:
    """No customer id/email → no request, no data (guest privacy)."""
    route = respx.get(f"{BASE}/rest/V1/orders").mock(
        return_value=Response(200, json={"items": [ORDER]})
    )
    assert await adapter.list_orders() == []
    assert not route.called
