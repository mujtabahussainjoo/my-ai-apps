"""Request/response schemas for provider + model management."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class ProviderIn(BaseModel):
    """Provider creation payload."""

    name: str = Field(min_length=1)
    provider_type: str
    api_key: str | None = None
    api_base_url: str | None = None
    organization_id: str | None = None
    project_id: str | None = None
    is_enabled: bool = True
    is_default: bool = False


class ProviderUpdate(BaseModel):
    """Provider update payload (api_key present ⇒ rotation)."""

    name: str | None = None
    api_key: str | None = None
    api_base_url: str | None = None
    organization_id: str | None = None
    project_id: str | None = None
    is_enabled: bool | None = None
    is_default: bool | None = None


class ProviderOut(BaseModel):
    """Provider representation — masked credential preview only."""

    id: uuid.UUID
    tenant_id: uuid.UUID | None
    name: str
    provider_type: str
    api_base_url: str | None
    organization_id: str | None
    project_id: str | None
    is_enabled: bool
    is_default: bool
    credential_masked: str | None
    credential_last_rotated_at: datetime | None
    created_at: datetime


class ModelIn(BaseModel):
    """Model registration payload."""

    provider_id: uuid.UUID
    name: str = Field(min_length=1)
    model_id: str = Field(min_length=1)
    purpose: str
    temperature: float = 0.3
    top_p: float = 1.0
    max_output_tokens: int = 1024
    timeout_seconds: int = 60
    max_retries: int = 2
    supports_streaming: bool = True
    context_window: int = 8192
    cost_per_input_token: float | None = None
    cost_per_output_token: float | None = None
    is_enabled: bool = True
    is_default_for_purpose: bool = False


class ModelUpdate(BaseModel):
    """Model update payload (whitelisted fields)."""

    name: str | None = None
    model_id: str | None = None
    purpose: str | None = None
    temperature: float | None = None
    top_p: float | None = None
    max_output_tokens: int | None = None
    timeout_seconds: int | None = None
    max_retries: int | None = None
    supports_streaming: bool | None = None
    context_window: int | None = None
    cost_per_input_token: float | None = None
    cost_per_output_token: float | None = None
    is_enabled: bool | None = None
    is_default_for_purpose: bool | None = None


class ModelOut(BaseModel):
    """Model registry entry."""

    id: uuid.UUID
    provider_id: uuid.UUID
    name: str
    model_id: str
    purpose: str
    temperature: float
    top_p: float
    max_output_tokens: int
    timeout_seconds: int
    max_retries: int
    supports_streaming: bool
    context_window: int
    cost_per_input_token: float | None
    cost_per_output_token: float | None
    is_enabled: bool
    is_default_for_purpose: bool
    created_at: datetime


class ConnectionTestOut(BaseModel):
    """Result of a provider connection test."""

    ok: bool
    detail: str


class PurposesOut(BaseModel):
    """Supported model purposes + provider types."""

    purposes: list[str]
    provider_types: list[str]
