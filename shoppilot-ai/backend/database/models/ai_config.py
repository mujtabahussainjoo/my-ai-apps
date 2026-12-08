"""AI configuration models: providers, credentials, models, agents,
prompts and guardrail policies."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.base import Base, TimestampMixin, UUIDPkMixin

if TYPE_CHECKING:
    from database.models.tenancy import Tenant


class ProviderConfig(Base, UUIDPkMixin, TimestampMixin):
    """An LLM provider configured by a tenant (or platform, tenant_id NULL)."""

    __tablename__ = "provider_configs"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_provider_configs_name_scope"),)

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(128))
    provider_type: Mapped[str] = mapped_column(
        String(32)
    )  # openai|anthropic|gemini|ollama|openai_compatible
    api_base_url: Mapped[str | None] = mapped_column(String(512))
    organization_id: Mapped[str | None] = mapped_column(String(128))
    project_id: Mapped[str | None] = mapped_column(String(128))
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)

    credentials: Mapped[ProviderCredential | None] = relationship(
        back_populates="provider", uselist=False, cascade="all, delete-orphan"
    )
    models: Mapped[list[ModelConfig]] = relationship(
        back_populates="provider", cascade="all, delete-orphan"
    )
    tenant: Mapped[Tenant | None] = relationship()


class ProviderCredential(Base, UUIDPkMixin, TimestampMixin):
    """Encrypted-at-rest provider API key. Never returned in plaintext."""

    __tablename__ = "provider_credentials"

    provider_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("provider_configs.id"), index=True, unique=True
    )
    credentials_encrypted: Mapped[str | None] = mapped_column(Text)
    masked_preview: Mapped[str | None] = mapped_column(String(32))
    last_rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    provider: Mapped[ProviderConfig] = relationship(back_populates="credentials")


class ModelConfig(Base, UUIDPkMixin, TimestampMixin):
    """A model entry in the registry, tied to a purpose."""

    __tablename__ = "model_configs"
    __table_args__ = (
        UniqueConstraint(
            "provider_id",
            "purpose",
            "model_id",
            name="uq_model_configs_provider_purpose_model",
        ),
    )

    provider_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("provider_configs.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    model_id: Mapped[str] = mapped_column(String(255))
    purpose: Mapped[str] = mapped_column(String(32), index=True)
    temperature: Mapped[float] = mapped_column(Float, default=0.3)
    top_p: Mapped[float] = mapped_column(Float, default=1.0)
    max_output_tokens: Mapped[int] = mapped_column(Integer, default=1024)
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=60)
    max_retries: Mapped[int] = mapped_column(Integer, default=2)
    supports_streaming: Mapped[bool] = mapped_column(Boolean, default=True)
    context_window: Mapped[int] = mapped_column(Integer, default=8192)
    cost_per_input_token: Mapped[float | None] = mapped_column(Float)
    cost_per_output_token: Mapped[float | None] = mapped_column(Float)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    is_default_for_purpose: Mapped[bool] = mapped_column(Boolean, default=False)

    provider: Mapped[ProviderConfig] = relationship(back_populates="models")


class AgentConfig(Base, UUIDPkMixin, TimestampMixin):
    """Runtime agent configuration (editable from the dashboard)."""

    __tablename__ = "agent_configs"
    __table_args__ = (UniqueConstraint("tenant_id", "key", name="uq_agent_configs_tenant_key"),)

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tenants.id"), index=True)
    key: Mapped[str] = mapped_column(String(64))  # order_agent, product_agent, …
    name: Mapped[str] = mapped_column(String(128))
    instructions: Mapped[str | None] = mapped_column(Text)
    allowed_tools: Mapped[list[str]] = mapped_column(JSON, default=list)
    model_config_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("model_configs.id"))
    guardrail_policy_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("guardrail_policies.id")
    )
    execution_limits: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    versions: Mapped[list[AgentVersion]] = relationship(
        back_populates="agent", cascade="all, delete-orphan"
    )


class AgentVersion(Base, UUIDPkMixin, TimestampMixin):
    """Immutable snapshot of an agent configuration version."""

    __tablename__ = "agent_versions"

    agent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_configs.id"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON)
    published_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)

    agent: Mapped[AgentConfig] = relationship(back_populates="versions")


class PromptTemplate(Base, UUIDPkMixin, TimestampMixin):
    """Prompt template with variables, stored outside application code."""

    __tablename__ = "prompt_templates"
    __table_args__ = (UniqueConstraint("tenant_id", "key", name="uq_prompt_templates_tenant_key"),)

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tenants.id"), index=True)
    key: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    versions: Mapped[list[PromptVersion]] = relationship(
        back_populates="template", cascade="all, delete-orphan"
    )


class PromptVersion(Base, UUIDPkMixin, TimestampMixin):
    """A versioned prompt body (draft → published → rolled back)."""

    __tablename__ = "prompt_versions"

    template_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("prompt_templates.id"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    body: Mapped[str] = mapped_column(Text)
    variables: Mapped[list[str]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default="draft", index=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)

    template: Mapped[PromptTemplate] = relationship(back_populates="versions")


class GuardrailPolicy(Base, UUIDPkMixin, TimestampMixin):
    """Tenant-configurable guardrail policy (JSON rules)."""

    __tablename__ = "guardrail_policies"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_guardrail_policies_tenant_name"),
    )

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(128))
    rules: Mapped[dict[str, Any]] = mapped_column(JSON)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ToolConfig(Base, UUIDPkMixin, TimestampMixin):
    """Per-tenant tool settings (enable/disable + tool-specific options)."""

    __tablename__ = "tool_configs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "tool_name", name="uq_tool_configs_tenant_tool"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    tool_name: Mapped[str] = mapped_column(String(128))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    settings: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class CustomTool(Base, UUIDPkMixin, TimestampMixin):
    """Tenant-defined HTTP/GraphQL tool for any commerce platform.

    Lets admins wire custom or platform-specific APIs (Shopify, WooCommerce,
    headless/custom backends) into the agent tool registry without code:
    each row declares an endpoint, parameter fields and auth strategy; the
    executor turns it into a live tool at registry build time.
    """

    __tablename__ = "custom_tools"

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(64))  # tool registry name (custom_*)
    title: Mapped[str] = mapped_column(String(128))
    description: Mapped[str] = mapped_column(Text, default="")
    # magento | shopify | woocommerce | custom
    platform: Mapped[str] = mapped_column(String(32), default="custom")
    # rest | graphql
    api_kind: Mapped[str] = mapped_column(String(16), default="rest")
    http_method: Mapped[str] = mapped_column(String(8), default="GET")
    # REST: path appended to the base URL (may contain {placeholders});
    # GraphQL: full endpoint path (query travels in the body).
    endpoint: Mapped[str] = mapped_column(String(512))
    graphql_query: Mapped[str | None] = mapped_column(Text)
    # Field definitions: [{name, type, required, location, description}]
    # location: path|query|body|graphql_variables
    params: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    # auth: none | store_integration (store's API token) | bearer (token_json)
    auth_mode: Mapped[str] = mapped_column(String(24), default="store_integration")
    token_encrypted: Mapped[str | None] = mapped_column(Text)
    requires_confirmation: Mapped[bool] = mapped_column(Boolean, default=False)
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=10)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
