"""Request/response schemas for the v1 REST API."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field

ItemT = TypeVar("ItemT")


class Paginated(BaseModel, Generic[ItemT]):
    """Standard list envelope."""

    items: list[ItemT]
    total: int
    page: int
    page_size: int


class LoginRequest(BaseModel):
    """Credentials for the login endpoint."""

    email: EmailStr
    password: str = Field(min_length=1)


class UserOut(BaseModel):
    """User representation — never includes secrets."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    is_active: bool
    is_platform_admin: bool
    tenant_id: uuid.UUID | None
    roles: list[str] = []
    last_login_at: datetime | None


class SessionOut(BaseModel):
    """Login response: principal + CSRF token for the double-submit header."""

    user: UserOut
    csrf_token: str
    expires_at: datetime


class CreateUserRequest(BaseModel):
    """User invitation/creation (admin)."""

    email: EmailStr
    password: str = Field(min_length=8)
    full_name: str = Field(min_length=1)
    tenant_id: uuid.UUID | None = None
    roles: list[str] = Field(default_factory=lambda: ["read_only"])
    is_platform_admin: bool = False


class ChangePasswordRequest(BaseModel):
    """Self-service password change."""

    current_password: str
    new_password: str = Field(min_length=8)


class TenantIn(BaseModel):
    """Tenant creation payload."""

    name: str = Field(min_length=2)
    slug: str | None = None
    admin_email: EmailStr | None = None
    admin_password: str | None = Field(default=None, min_length=8)
    admin_full_name: str | None = None


class TenantUpdate(BaseModel):
    """Tenant update payload."""

    name: str | None = None
    is_active: bool | None = None


class TenantOut(BaseModel):
    """Tenant representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    is_active: bool
    logo_url: str | None = None
    conversation_retention_days: int | None
    settings: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime


class StoreIn(BaseModel):
    """Store creation payload."""

    name: str = Field(min_length=1)
    base_url: str = Field(min_length=4)
    platform: str = "magento"
    is_default: bool = False
    settings: dict[str, Any] | None = None


class StoreUpdate(BaseModel):
    """Store update payload."""

    name: str | None = None
    base_url: str | None = None
    is_active: bool | None = None
    is_default: bool | None = None


class StoreOut(BaseModel):
    """Store representation (widget key is public, not a secret)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    platform: str
    base_url: str
    is_active: bool
    is_default: bool
    settings: dict[str, Any] | None
    widget_key: str | None = None
    created_at: datetime
