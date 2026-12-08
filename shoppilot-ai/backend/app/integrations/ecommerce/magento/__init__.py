"""Magento REST adapter (the first supported integration).

Uses integration access tokens (Bearer) against ``/rest/V1``. Business rules
(enforceable cancels/refunds, order ownership) remain on the Magento side —
the adapter never bypasses them.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

import httpx
import structlog

from app.integrations.ecommerce.base import (
    CommerceAdapter,
    CommerceOrder,
    CommerceOrderItem,
    CommerceProduct,
    IntegrationError,
)

logger = structlog.get_logger(__name__)


class MagentoAdapter(CommerceAdapter):
    """Magento 2 REST adapter."""

    platform = "magento"

    def __init__(
        self,
        *,
        base_url: str,
        access_token: str,
        timeout_seconds: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = httpx.AsyncClient(
            base_url=f"{self.base_url}/rest/V1",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
            timeout=timeout_seconds,
            transport=transport,
        )

    # ---------------------------------------------------------------- health
    async def health_check(self, timeout_seconds: int = 5) -> bool:
        """Store config lookup as the connectivity probe."""
        try:
            response = await self._client.get("/store/storeConfigs", timeout=timeout_seconds)
            return response.status_code == 200
        except (httpx.HTTPError, IntegrationError) as exc:
            logger.info("magento.health_failed", error=str(exc))
            return False

    # ---------------------------------------------------------------- orders
    async def get_order(self, order_id: str) -> CommerceOrder:
        """Fetch one order by entity id or increment id.

        Tries the entity-id path first; falls back to an increment-id search.
        """
        try:
            response = await self._request("GET", f"/orders/{order_id}")
            if isinstance(response, dict) and response.get("entity_id") is not None:
                return self._map_order(response)
        except IntegrationError as exc:
            # Only a missing resource falls through to the increment-id search;
            # auth/connection errors must surface immediately.
            if "not found" not in exc.message.lower():
                raise
        orders = await self._search_orders(
            "searchCriteria[filter_groups][0][filters][0][field]=increment_id"
            f"&searchCriteria[filter_groups][0][filters][0][value]={order_id}"
            "&searchCriteria[pageSize]=1"
        )
        if not orders:
            raise IntegrationError(self.platform, f"Order not found: {order_id}")
        return orders[0]

    async def list_orders(
        self,
        *,
        customer_id: str | None = None,
        email: str | None = None,
        limit: int = 5,
    ) -> list[CommerceOrder]:
        """Recent orders, newest first, scoped to a customer id or email.

        No unfiltered listing: a guest chat without any identity gets no
        order data (guest order lookup is email-based, customer-provided).
        """
        if not customer_id and not email:
            return []
        criteria = (
            f"searchCriteria[sortOrders][0][field]=created_at&"
            f"searchCriteria[sortOrders][0][direction]=DESC&searchCriteria[pageSize]={limit}"
        )
        groups: list[str] = []
        if customer_id:
            groups.append(
                f"searchCriteria[filter_groups][{len(groups)}][filters][0][field]=customer_id"
                f"&searchCriteria[filter_groups][{len(groups)}][filters][0][value]={customer_id}"
            )
        if email:
            groups.append(
                f"searchCriteria[filter_groups][{len(groups)}][filters][0][field]=customer_email"
                f"&searchCriteria[filter_groups][{len(groups)}][filters][0][value]={quote(email)}"
            )
        criteria += "&" + "&".join(groups)
        return await self._search_orders(criteria)

    async def cancel_order(self, order_id: str, *, reason: str | None = None) -> CommerceOrder:
        """Cancel via Magento's own endpoint (platform rules enforced there)."""
        entity_id = await self._entity_id_for(order_id)
        response = await self._request("POST", f"/orders/{entity_id}/cancel")
        if response is not True:
            raise IntegrationError(self.platform, "Magento refused the cancellation.")
        logger.info("magento.order_cancelled", order_id=order_id, reason=reason)
        return await self.get_order(entity_id)

    async def create_refund(
        self, order_id: str, *, items: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        """Issue a creditmemo (offline refund) via ``/order/{id}/refund``."""
        entity_id = await self._entity_id_for(order_id)
        payload: dict[str, Any] = {}
        if items:
            payload["items"] = [
                {"order_item_id": item.get("order_item_id"), "qty": item.get("qty", 1)}
                for item in items
            ]
        response = await self._request("POST", f"/order/{entity_id}/refund", payload)
        return {"refunded": True, "result": response}

    async def create_return(
        self, order_id: str, *, items: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        """Initiate an RMA via the Returns API (requires Magento_Rma module)."""
        entity_id = await self._entity_id_for(order_id)
        order = await self.get_order(entity_id)
        payload = {
            "rmaDataObject": {
                "order_id": entity_id,
                "status": "pending",
                "items": [
                    {
                        "order_item_id": item.get("order_item_id"),
                        "qty_requested": item.get("qty", 1),
                    }
                    for item in (items or [])
                ],
            }
        }
        try:
            response = await self._request("POST", "/returns", payload)
        except IntegrationError as exc:  # noqa: TRY203
            if "404" in str(exc) or "not found" in exc.message.lower():
                raise IntegrationError(
                    self.platform,
                    "The Returns (RMA) module is not enabled on this Magento instance.",
                ) from exc
        _ = order
        rma: dict[str, Any] = response if isinstance(response, dict) else {"result": response}
        return rma

    # -------------------------------------------------------------- products
    async def search_products(
        self,
        *,
        query: str,
        price_max: float | None = None,
        limit: int = 5,
        category_ids: list[int] | None = None,
    ) -> list[CommerceProduct]:
        """Search by name/SKU (optionally scoped to category ids + price)."""
        groups: list[str] = []
        filter_group = 0
        if query.strip():
            groups += [
                f"searchCriteria[filter_groups][{filter_group}][filters][0][field]=name",
                f"searchCriteria[filter_groups][{filter_group}][filters][0][value]=%25"
                + httpx.QueryParams({"v": query})["v"]
                + "%25",
                f"searchCriteria[filter_groups][{filter_group}][filters][0][condition_type]=like",
            ]
            filter_group += 1
        if category_ids:
            groups += [
                f"searchCriteria[filter_groups][{filter_group}][filters][0][field]=category_id",
                f"searchCriteria[filter_groups][{filter_group}][filters][0][value]="
                + ",".join(str(cid) for cid in category_ids),
                f"searchCriteria[filter_groups][{filter_group}][filters][0][condition_type]=in",
            ]
            filter_group += 1
        if price_max is not None:
            groups += [
                f"searchCriteria[filter_groups][{filter_group}][filters][0][field]=price",
                f"searchCriteria[filter_groups][{filter_group}][filters][0][value]={price_max}",
                f"searchCriteria[filter_groups][{filter_group}][filters][0][condition_type]=lteq",
            ]
        groups.append(f"searchCriteria[pageSize]={limit}")
        response = await self._request("GET", f"/products?{'&'.join(groups)}")
        products = (response or {}).get("items", [])
        return [self._map_product(p) for p in products]

    async def list_categories(self) -> list[dict[str, Any]]:
        """Flattened catalog category tree: [{id, name, parent_id, child_ids}]."""
        response = await self._request("GET", "/categories?rootCategoryId=2")
        flat: list[dict[str, Any]] = []

        def walk(nodes: list[dict[str, Any]], parent: int | None) -> None:
            for node in nodes or []:
                node_id = int(node["id"])
                child_ids = [int(child["id"]) for child in (node.get("children_data") or [])]
                flat.append(
                    {
                        "id": node_id,
                        "name": str(node.get("name", "")),
                        "parent_id": parent,
                        "child_ids": child_ids,
                    }
                )
                walk(node.get("children_data") or [], node_id)

        walk(response.get("children_data", []), int(response.get("id", 2)))
        return flat

    def descendant_ids(self, flat: list[dict[str, Any]], category_id: int) -> list[int]:
        """The category id plus all its descendant ids (products attach to leaves)."""
        ids = [category_id]
        changed = True
        while changed:
            changed = False
            for entry in flat:
                if entry["parent_id"] in ids and entry["id"] not in ids:
                    ids.append(entry["id"])
                    changed = True
        return ids

    async def find_category_ids(self, *, query: str, limit: int = 5) -> list[dict[str, Any]]:
        """Match category names (case-insensitive, any query word) → ids + descendants."""
        words = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) > 2]
        flat = await self.list_categories()
        matches = [
            entry
            for entry in flat
            if words and any(word in entry["name"].lower() for word in words)
        ]
        results: list[dict[str, Any]] = []
        for entry in matches[:limit]:
            results.append(
                {
                    "id": entry["id"],
                    "name": entry["name"],
                    "category_ids": self.descendant_ids(flat, entry["id"]),
                }
            )
        return results

    async def get_product(self, sku: str) -> CommerceProduct:
        """Product details by SKU."""
        response = await self._request("GET", f"/products/{httpx.QueryParams({'sku': sku})['sku']}")
        return self._map_product(response)

    async def check_inventory(self, skus: list[str]) -> list[dict[str, Any]]:
        """Source-item inventory for SKUs (Multi-Inventory API)."""
        criteria = "&".join(
            f"searchCriteria[filter_groups][0][filters][0][value][]={sku}" for sku in skus
        )
        response = await self._request(
            "GET",
            f"/inventory/source-items?searchCriteria[filter_groups][0][filters][0][field]=sku&{criteria}",
        )
        items: list[dict[str, Any]] = (response or {}).get("items", [])
        return items

    # -------------------------------------------------------------- customer
    async def get_customer(self, customer_id: str) -> dict[str, Any]:
        """Minimal non-sensitive customer view."""
        response = await self._request("GET", f"/customers/{customer_id}")
        return {
            "id": str(response.get("id", "")),
            "email": response.get("email"),
            "first_name": response.get("firstname"),
            "last_name": response.get("lastname"),
        }

    async def store_config(self) -> list[dict[str, Any]]:
        """Store configuration summary."""
        response = await self._request("GET", "/store/storeConfigs")
        stores = response if isinstance(response, list) else [response]
        return [
            {
                "id": s.get("id"),
                "code": s.get("code"),
                "name": s.get("name"),
                "locale": s.get("locale"),
                "currency": s.get("base_currency_code"),
            }
            for s in stores
        ]

    # ------------------------------------------------------------- internals
    async def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
        """Authenticated request with error normalization."""
        try:
            response = await self._client.request(method, path, json=payload)
        except httpx.HTTPError as exc:
            raise IntegrationError(self.platform, f"Connection error: {exc}") from exc
        if response.status_code == 404:
            raise IntegrationError(self.platform, f"Resource not found: {path}")
        if response.status_code == 401:
            raise IntegrationError(self.platform, "Authentication failed — check the access token.")
        if response.status_code >= 400:
            detail = self._error_detail(response)
            raise IntegrationError(self.platform, f"HTTP {response.status_code}: {detail}")
        if response.status_code == 200 and response.headers.get("content-type", "").startswith(
            "application/json"
        ):
            return response.json()
        return response.text or True

    @staticmethod
    def _error_detail(response: httpx.Response) -> str:
        """Extract Magento's message from an error payload."""
        try:
            body = response.json()
            messages = body.get("message") or body.get("parameters", {}).get("input")
            return str(messages)[:300]
        except Exception:  # noqa: BLE001
            return response.text[:300]

    async def _entity_id_for(self, order_id: str) -> str:
        """Resolve numeric entity id (accepts increment ids)."""
        if order_id.isdigit():
            return order_id
        order = await self.get_order(order_id)
        return order.id

    async def _search_orders(self, criteria: str) -> list[CommerceOrder]:
        """Run an order search and map results."""
        response = await self._request("GET", f"/orders?{criteria}")
        items = (response or {}).get("items", [])
        return [self._map_order(o) for o in items]

    @staticmethod
    def _map_order(data: dict[str, Any]) -> CommerceOrder:
        """Map a Magento order to the neutral DTO."""
        items = [
            CommerceOrderItem(
                sku=str(item.get("sku", "")),
                name=str(item.get("name", "")),
                qty=float(item.get("qty_ordered", 0) or 0),
                price=float(item.get("price", 0) or 0),
            )
            for item in data.get("items", [])
            if item.get("product_type") != "configurable"
        ]
        return CommerceOrder(
            id=str(data.get("entity_id", "")),
            increment_id=str(data.get("increment_id", "")),
            status=str(data.get("status", "")),
            state=str(data.get("state", "")),
            grand_total=float(data.get("grand_total", 0) or 0),
            currency=str(data.get("order_currency_code") or data.get("store_currency_code") or ""),
            created_at=str(data.get("created_at", "")),
            customer_id=str(data.get("customer_id")) if data.get("customer_id") else None,
            items=items,
            can_cancel=bool(data.get("can_cancel", False)),
            total_refunded=float(data.get("total_refunded", 0) or 0),
            customer_email=(str(data["customer_email"]) if data.get("customer_email") else None),
        )

    @staticmethod
    def _map_product(data: dict[str, Any]) -> CommerceProduct:
        """Map a Magento product to the neutral DTO."""
        extension = data.get("extension_attributes") or {}
        stock_items = extension.get("stock_items") or []
        stock = stock_items[0] if stock_items else {}
        custom = {
            a.get("attribute_code", ""): a.get("value")
            for a in (data.get("custom_attributes") or [])
        }
        return CommerceProduct(
            sku=str(data.get("sku", "")),
            name=str(data.get("name", "")),
            price=float(data["price"]) if data.get("price") is not None else None,
            status=int(data.get("status", 0) or 0),
            stock_qty=float(stock["qty"]) if stock.get("qty") is not None else None,
            is_in_stock=bool(stock.get("is_in_stock"))
            if stock.get("is_in_stock") is not None
            else None,
            attributes=custom,
        )

    async def close(self) -> None:
        """Close the HTTP client."""
        await self._client.aclose()
