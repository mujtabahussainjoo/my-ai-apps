"""Commerce integration abstraction — platform-neutral adapter contract.

Magento is the first implementation (``adapters/magento``); Shopify and
WooCommerce plug in without touching agents or tools. All operations pass
through the tool security layer — the LLM can select a tool but never bypass
platform business rules.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class CommerceOrderItem:
    """One line item of an order."""

    sku: str
    name: str
    qty: float
    price: float


@dataclass(frozen=True)
class CommerceOrder:
    """Platform-neutral order view."""

    id: str
    increment_id: str
    status: str
    state: str
    grand_total: float
    currency: str
    created_at: str
    customer_id: str | None
    items: list[CommerceOrderItem] = field(default_factory=list)
    can_cancel: bool = False
    total_refunded: float = 0.0
    customer_email: str | None = None

    def summary(self) -> dict[str, Any]:
        """Compact form for agent context."""
        return {
            "id": self.increment_id,
            "status": self.status,
            "total": f"{self.grand_total} {self.currency}",
            "created_at": self.created_at,
            "can_cancel": self.can_cancel,
            "customer_id": self.customer_id,
            "customer_email": self.customer_email,
            "items": [
                {"sku": i.sku, "name": i.name, "qty": i.qty, "price": i.price} for i in self.items
            ],
        }

    def owned_by(
        self, *, customer_id: str | None, customer_email: str | None
    ) -> bool:
        """True when the order belongs to the given (logged-in) customer.

        Matches by account id or, for guest checkouts, by the checkout email
        the logged-in customer used.
        """
        if customer_id and self.customer_id and str(self.customer_id) == str(customer_id):
            return True
        if customer_email and self.customer_email:
            return self.customer_email.lower() == customer_email.lower()
        return False


@dataclass(frozen=True)
class CommerceProduct:
    """Platform-neutral product view."""

    sku: str
    name: str
    price: float | None
    status: int  # 1 enabled / 0 disabled
    stock_qty: float | None
    is_in_stock: bool | None
    attributes: dict[str, Any] = field(default_factory=dict)

    def summary(self) -> dict[str, Any]:
        """Compact form for agent context."""
        return {
            "sku": self.sku,
            "name": self.name,
            "price": self.price,
            "in_stock": self.is_in_stock,
            "stock_qty": self.stock_qty,
        }


class IntegrationError(Exception):
    """Structured integration failure (surfaced to agents via tool layer)."""

    def __init__(self, platform: str, message: str) -> None:
        super().__init__(f"{platform}: {message}")
        self.platform = platform
        self.message = message


class CommerceAdapter(ABC):
    """Contract every e-commerce platform adapter must satisfy."""

    platform: str

    @abstractmethod
    async def health_check(self, timeout_seconds: int = 5) -> bool:
        """Cheap connectivity/auth probe."""

    @abstractmethod
    async def get_order(self, order_id: str) -> CommerceOrder:
        """Fetch one order by increment id or entity id."""

    @abstractmethod
    async def list_orders(
        self,
        *,
        customer_id: str | None = None,
        email: str | None = None,
        limit: int = 5,
    ) -> list[CommerceOrder]:
        """Recent orders, scoped to a customer id or (guest) email."""

    @abstractmethod
    async def cancel_order(self, order_id: str, *, reason: str | None = None) -> CommerceOrder:
        """Cancel an order (platform business rules apply)."""

    @abstractmethod
    async def create_refund(
        self, order_id: str, *, items: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        """Issue a creditmemo/refund for an order."""

    @abstractmethod
    async def create_return(
        self, order_id: str, *, items: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        """Initiate a return/RMA (where the platform supports it)."""

    @abstractmethod
    async def search_products(
        self,
        *,
        query: str,
        price_max: float | None = None,
        limit: int = 5,
        category_ids: list[int] | None = None,
    ) -> list[CommerceProduct]:
        """Search the catalog by name/SKU (optionally scoped to categories)."""

    async def list_categories(self) -> list[dict[str, Any]]:
        """Flattened category tree (platforms that support it)."""
        return []

    async def find_category_ids(self, *, query: str, limit: int = 5) -> list[dict[str, Any]]:
        """Match category names → ids (with descendants); empty when unsupported."""
        return []

    @abstractmethod
    async def get_product(self, sku: str) -> CommerceProduct:
        """Product details + stock by SKU."""

    @abstractmethod
    async def check_inventory(self, skus: list[str]) -> list[dict[str, Any]]:
        """Source-item inventory levels for SKUs."""

    @abstractmethod
    async def get_customer(self, customer_id: str) -> dict[str, Any]:
        """Customer details (minimal, non-sensitive view)."""

    @abstractmethod
    async def store_config(self) -> list[dict[str, Any]]:
        """Store configuration summary (name, locales, currency)."""

    @abstractmethod
    async def close(self) -> None:
        """Release HTTP resources."""
