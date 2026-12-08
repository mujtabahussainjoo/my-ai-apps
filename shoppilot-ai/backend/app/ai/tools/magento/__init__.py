"""Real Magento tools — execute through the tool security layer.

Store resolution: the conversation's store, else the tenant default. Every
failure is structured (IntegrationError/ConfigurationError) so agents degrade
honestly instead of inventing store data.
"""

from __future__ import annotations

from abc import ABC
from typing import Any, ClassVar

from pydantic import BaseModel, Field

from app.ai.tools.base_tool import Tool, ToolContext, ToolResult
from app.integrations.ecommerce import StoreResolver
from app.integrations.ecommerce.base import CommerceAdapter, IntegrationError


class MagentoOrderGetInput(BaseModel):
    """Input schema for ``magento_order_get``."""

    order_id: str = Field(min_length=1, max_length=64)


class MagentoOrderListInput(BaseModel):
    """Input schema for ``magento_order_list``."""

    customer_id: str | None = Field(default=None, max_length=64)
    customer_email: str | None = Field(default=None, max_length=200)
    limit: int = Field(default=5, ge=1, le=50)


class MagentoOrderCancelInput(BaseModel):
    """Input schema for ``magento_order_cancel`` (confirmation-gated)."""

    order_id: str = Field(min_length=1, max_length=64)
    reason: str | None = Field(default=None, max_length=500)


class MagentoRefundInput(BaseModel):
    """Input schema for ``magento_refund_create`` (confirmation-gated)."""

    order_id: str = Field(min_length=1, max_length=64)
    items: list[dict[str, Any]] | None = None


class MagentoProductSearchInput(BaseModel):
    """Input schema for ``magento_product_search``."""

    query: str = Field(default="", max_length=200)
    price_max: float | None = None
    limit: int = Field(default=5, ge=1, le=20)
    category_ids: list[int] | None = None


class MagentoProductGetInput(BaseModel):
    """Input schema for ``magento_product_get``."""

    sku: str = Field(min_length=1, max_length=64)


class MagentoReturnCreateInput(BaseModel):
    """Input schema for ``magento_return_create`` (confirmation-gated)."""

    order_id: str = Field(min_length=1, max_length=64)
    items: list[dict[str, Any]] | None = None


class MagentoStoreConfigInput(BaseModel):
    """Input schema for ``magento_store_config``."""


class MagentoTool(Tool, ABC):
    """Shared adapter resolution for Magento tools."""

    platform: ClassVar[str] = "magento"

    async def adapter(self, ctx: ToolContext) -> CommerceAdapter:
        """Resolve the adapter from the conversation's store (or tenant default)."""
        resolver = StoreResolver(ctx.db)
        store, adapter = await resolver.resolve(
            tenant_id=ctx.tenant_id,
            conversation_id=ctx.conversation_id,
        )
        _ = store
        resolved: CommerceAdapter = adapter
        return resolved

    def _typed[T: BaseModel](self, params: BaseModel, cls: type[T]) -> T:
        """Narrow the validated params to the tool's input model."""
        return params if isinstance(params, cls) else cls.model_validate(params.model_dump())

    def _handle_integration_error(self, exc: IntegrationError) -> ToolResult:
        """Map integration errors to structured tool failures."""
        return ToolResult(
            ok=False,
            error_code="configuration_error"
            if "not configured" in exc.message.lower()
            else "integration_error",
            error_message=exc.message,
        )


class MagentoOrderGetTool(MagentoTool):
    """Retrieve a single order."""

    name = "magento_order_get"
    description = "Get order status and details from Magento."
    input_model = MagentoOrderGetInput
    rest_endpoints = ("GET /rest/V1/orders/{incrementId}",)
    rest_endpoints = ("GET /rest/V1/orders/{incrementId}",)

    async def execute(self, ctx: ToolContext, params: BaseModel) -> ToolResult:
        """Fetch and summarize one order."""
        typed = self._typed(params, MagentoOrderGetInput)
        try:
            adapter = await self.adapter(ctx)
            order = await adapter.get_order(typed.order_id)
        except IntegrationError as exc:
            return self._handle_integration_error(exc)
        finally:
            pass
        return ToolResult(ok=True, data={"order": order.summary()})


class MagentoOrderListTool(MagentoTool):
    """List a customer's recent orders."""

    name = "magento_order_list"
    description = "List recent orders for a customer."
    rest_endpoints = ("GET /rest/V1/orders?searchCriteria[filter_groups][...]=email/CustomerEmail",)
    input_model = MagentoOrderListInput
    idempotent = True

    async def execute(self, ctx: ToolContext, params: BaseModel) -> ToolResult:
        """Fetch recent orders."""
        typed = self._typed(params, MagentoOrderListInput)
        try:
            adapter = await self.adapter(ctx)
            orders = await adapter.list_orders(
                customer_id=typed.customer_id or ctx.customer_id,
                email=typed.customer_email,
                limit=typed.limit,
            )
        except IntegrationError as exc:
            return self._handle_integration_error(exc)
        return ToolResult(
            ok=True,
            data={"orders": [o.summary() for o in orders], "count": len(orders)},
        )


class MagentoOrderCancelTool(MagentoTool):
    """Cancel an order (confirmation-gated via the security layer)."""

    name = "magento_order_cancel"
    description = "Cancel an order (requires explicit customer confirmation)."
    input_model = MagentoOrderCancelInput
    rest_endpoints = ("POST /rest/V1/orders/{id}/cancel",)
    requires_confirmation = True

    async def execute(self, ctx: ToolContext, params: BaseModel) -> ToolResult:
        """Cancel through Magento's own business rules."""
        typed = self._typed(params, MagentoOrderCancelInput)
        try:
            adapter = await self.adapter(ctx)
            order = await adapter.cancel_order(typed.order_id, reason=typed.reason)
        except IntegrationError as exc:
            return self._handle_integration_error(exc)
        return ToolResult(
            ok=True,
            data={"order": order.summary(), "message": f"Order {order.increment_id} cancelled."},
        )


class MagentoRefundTool(MagentoTool):
    """Issue a refund/creditmemo (confirmation-gated)."""

    name = "magento_refund_create"
    description = "Create a refund (creditmemo) for an order (requires confirmation)."
    input_model = MagentoRefundInput
    rest_endpoints = ("POST /rest/V1/order/{id}/refund",)
    requires_confirmation = True

    async def execute(self, ctx: ToolContext, params: BaseModel) -> ToolResult:
        """Run the refund through the platform."""
        typed = self._typed(params, MagentoRefundInput)
        try:
            adapter = await self.adapter(ctx)
            result = await adapter.create_refund(typed.order_id, items=typed.items)
        except IntegrationError as exc:
            return self._handle_integration_error(exc)
        return ToolResult(ok=True, data=result)


class MagentoReturnCreateTool(MagentoTool):
    """Initiate a return/RMA (confirmation-gated)."""

    name = "magento_return_create"
    description = "Create a return (RMA) for an order (requires confirmation)."
    input_model = MagentoReturnCreateInput
    rest_endpoints = ("POST /rest/V1/rma",)
    requires_confirmation = True

    async def execute(self, ctx: ToolContext, params: BaseModel) -> ToolResult:
        """Create the RMA through the platform."""
        typed = self._typed(params, MagentoReturnCreateInput)
        try:
            adapter = await self.adapter(ctx)
            result = await adapter.create_return(typed.order_id, items=typed.items)
        except IntegrationError as exc:
            return self._handle_integration_error(exc)
        return ToolResult(ok=True, data=result)


class MagentoProductSearchTool(MagentoTool):
    """Search the catalog."""

    name = "magento_product_search"
    description = "Search products in the Magento catalog."
    input_model = MagentoProductSearchInput
    rest_endpoints = ("GET /rest/V1/products?searchCriteria[filters][condition_type]=like",)
    idempotent = True

    async def execute(self, ctx: ToolContext, params: BaseModel) -> ToolResult:
        """Search and map products."""
        typed = self._typed(params, MagentoProductSearchInput)
        try:
            adapter = await self.adapter(ctx)
            products = await adapter.search_products(
                query=typed.query,
                price_max=typed.price_max,
                limit=typed.limit,
                category_ids=typed.category_ids,
            )
        except IntegrationError as exc:
            return self._handle_integration_error(exc)
        return ToolResult(
            ok=True,
            data={"products": [p.summary() for p in products], "count": len(products)},
        )


class MagentoProductGetTool(MagentoTool):
    """Product details + stock."""

    name = "magento_product_get"
    description = "Get product details, price and stock by SKU."
    input_model = MagentoProductGetInput
    rest_endpoints = ("GET /rest/V1/products/{sku}",)
    idempotent = True

    async def execute(self, ctx: ToolContext, params: BaseModel) -> ToolResult:
        """Fetch one product."""
        typed = self._typed(params, MagentoProductGetInput)
        try:
            adapter = await self.adapter(ctx)
            product = await adapter.get_product(typed.sku)
        except IntegrationError as exc:
            return self._handle_integration_error(exc)
        return ToolResult(ok=True, data={"product": product.summary()})


class MagentoInventoryCheckTool(MagentoTool):
    """Inventory source items for SKUs."""

    name = "magento_inventory_check"
    description = "Check inventory levels for SKUs."
    input_model = MagentoProductGetInput
    rest_endpoints = ("GET /rest/V1/inventory/source-items?skus=...",)
    idempotent = True

    async def execute(self, ctx: ToolContext, params: BaseModel) -> ToolResult:
        """Check stock for one SKU."""
        typed = self._typed(params, MagentoProductGetInput)
        try:
            adapter = await self.adapter(ctx)
            items = await adapter.check_inventory([typed.sku])
        except IntegrationError as exc:
            return self._handle_integration_error(exc)
        return ToolResult(
            ok=True,
            data={
                "items": [
                    {"sku": i.get("sku"), "qty": i.get("quantity"), "status": i.get("status")}
                    for i in items
                ]
            },
        )


class MagentoCategorySearchInput(BaseModel):
    """Input schema for ``magento_category_search``."""

    query: str = Field(min_length=1, max_length=100)


class MagentoCategorySearchTool(MagentoTool):
    """Find catalog categories matching a name (with descendant ids)."""

    name = "magento_category_search"
    description = (
        "Find product categories matching a name (e.g. 'electronics', "
        "'headphones'); returns category ids the product search can filter on."
    )
    input_model = MagentoCategorySearchInput
    rest_endpoints = ("GET /rest/V1/categories?rootCategoryId=2",)
    idempotent = True

    async def execute(self, ctx: ToolContext, params: BaseModel) -> ToolResult:
        """Match category names for browsing/filtering."""
        typed = self._typed(params, MagentoCategorySearchInput)
        try:
            adapter = await self.adapter(ctx)
            matches = await adapter.find_category_ids(query=typed.query)
        except IntegrationError as exc:
            return self._handle_integration_error(exc)
        return ToolResult(ok=True, data={"categories": matches, "count": len(matches)})


class MagentoStoreConfigTool(MagentoTool):
    """Store configuration summary."""

    name = "magento_store_config"
    description = "Get the store configuration (names, locales, currency)."
    input_model = MagentoStoreConfigInput
    rest_endpoints = ("GET /rest/V1/store/storeConfigs",)
    idempotent = True

    async def execute(self, ctx: ToolContext, params: BaseModel) -> ToolResult:
        """Fetch store configs."""
        _ = self._typed(params, MagentoStoreConfigInput)
        try:
            adapter = await self.adapter(ctx)
            config = await adapter.store_config()
        except IntegrationError as exc:
            return self._handle_integration_error(exc)
        return ToolResult(ok=True, data={"stores": config})
