"""Tenancy models: tenants, stores, store integrations."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.base import Base, TimestampMixin, UUIDPkMixin

if TYPE_CHECKING:
    from database.models.identity import User


class Tenant(Base, UUIDPkMixin, TimestampMixin):
    """Isolated customer organization owning stores and configuration."""

    __tablename__ = "tenants"

    name: Mapped[str] = mapped_column(String(255))
    slug: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Branding: relative path (under MEDIA_ROOT) of the uploaded tenant logo.
    logo_path: Mapped[str | None] = mapped_column(String(512))
    # Retention policy for conversation data (days); NULL = platform default.
    conversation_retention_days: Mapped[int | None] = mapped_column(Integer)
    settings: Mapped[dict[str, object] | None] = mapped_column(JSON)

    users: Mapped[list[User]] = relationship("User", back_populates="tenant", lazy="noload")
    stores: Mapped[list[Store]] = relationship(
        back_populates="tenant", cascade="all, delete-orphan", lazy="selectin"
    )


class Store(Base, UUIDPkMixin, TimestampMixin):
    """An e-commerce storefront (e.g. one Magento instance) of a tenant."""

    __tablename__ = "stores"

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    platform: Mapped[str] = mapped_column(String(32), default="magento", index=True)
    base_url: Mapped[str] = mapped_column(String(512))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    # Public widget key (chat widget embedding); rotated via the dashboard.
    widget_public_key: Mapped[str | None] = mapped_column(String(64), unique=True, index=True)
    settings: Mapped[dict[str, object] | None] = mapped_column(JSON)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    tenant: Mapped[Tenant] = relationship(back_populates="stores")

    @property
    def widget_key(self) -> str | None:
        """Alias used by the API schema (public, not a secret)."""
        return self.widget_public_key


class StoreIntegration(Base, UUIDPkMixin, TimestampMixin):
    """Credentials + connection state for a store's platform integration.

    Secrets are stored encrypted (Phase 3); this table carries the metadata
    and last-health state.
    """

    __tablename__ = "store_integrations"

    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stores.id"), index=True, unique=True)
    integration_type: Mapped[str] = mapped_column(String(32), default="magento_rest")
    api_base_url: Mapped[str] = mapped_column(String(512))
    # Encrypted credential (Fernet ciphertext) — never returned in plaintext.
    credentials_encrypted: Mapped[str | None] = mapped_column(Text)
    credential_last_rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_connected: Mapped[bool] = mapped_column(Boolean, default=False)
    last_health_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_health_status: Mapped[str | None] = mapped_column(String(32))
    last_health_error: Mapped[str | None] = mapped_column(Text)

    store: Mapped[Store] = relationship()
