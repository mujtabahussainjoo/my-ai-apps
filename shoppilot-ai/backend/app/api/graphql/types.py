"""GraphQL types (Strawberry) — mirrors REST outputs, shared services."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Annotated

import strawberry

if TYPE_CHECKING:
    from database.models import Store, Tenant, User


@strawberry.type
class UserType:
    """Dashboard user."""

    id: strawberry.ID
    email: str
    full_name: str
    is_active: bool
    is_platform_admin: bool
    tenant_id: strawberry.ID | None
    roles: list[str]

    @classmethod
    def from_model(cls, user: User) -> UserType:
        """Build from a User row."""
        return cls(
            id=strawberry.ID(str(user.id)),
            email=user.email,
            full_name=user.full_name,
            is_active=user.is_active,
            is_platform_admin=user.is_platform_admin,
            tenant_id=strawberry.ID(str(user.tenant_id)) if user.tenant_id else None,
            roles=sorted(r.name for r in user.roles),
        )


@strawberry.type
class TenantType:
    """Tenant organization."""

    id: strawberry.ID
    name: str
    slug: str
    is_active: bool
    logo_url: str | None

    @classmethod
    def from_model(cls, tenant: Tenant) -> TenantType:
        """Build from a Tenant row."""
        from app.services.tenant_service import tenant_logo_url

        return cls(
            id=strawberry.ID(str(tenant.id)),
            name=tenant.name,
            slug=tenant.slug,
            is_active=tenant.is_active,
            logo_url=tenant_logo_url(tenant),
        )


@strawberry.type
class StoreType:
    """E-commerce storefront."""

    id: strawberry.ID
    tenant_id: strawberry.ID
    name: str
    platform: str
    base_url: str
    is_active: bool
    is_default: bool

    @classmethod
    def from_model(cls, store: Store) -> StoreType:
        """Build from a Store row."""
        return cls(
            id=strawberry.ID(str(store.id)),
            tenant_id=strawberry.ID(str(store.tenant_id)),
            name=store.name,
            platform=store.platform,
            base_url=store.base_url,
            is_active=store.is_active,
            is_default=store.is_default,
        )


@strawberry.input
class CreateStoreInput:
    """Create-store input."""

    name: str
    base_url: str
    platform: str = "magento"
    is_default: bool = False


@strawberry.input
class UpdateStoreInput:
    """Update-store input."""

    id: strawberry.ID
    name: str | None = None
    base_url: str | None = None
    is_active: bool | None = None
    is_default: bool | None = None


@strawberry.type
class TenantNotFound:
    """Error result: tenant does not exist."""

    message: str = "Tenant not found."


@strawberry.type
class StoreNotFound:
    """Error result: store does not exist (or is not yours)."""

    message: str = "Store not found."


@strawberry.type
class Forbidden:
    """Error result: authorization failure."""

    message: str = "Not allowed."


StoreResult = Annotated[
    "StoreType | StoreNotFound | Forbidden",
    strawberry.union("StoreResult"),
]
TenantResult = Annotated[
    "TenantType | TenantNotFound | Forbidden", strawberry.union("TenantResult")
]


def uuid_from_id(value: strawberry.ID) -> uuid.UUID:
    """Parse a strawberry ID into UUID (raises on invalid)."""
    return uuid.UUID(str(value))
