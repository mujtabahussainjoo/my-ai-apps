"""Operational models: conversations, tool executions, tickets, feedback."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.base import Base, TimestampMixin, UUIDPkMixin


class Conversation(Base, UUIDPkMixin, TimestampMixin):
    """A customer conversation scoped to a tenant + store."""

    __tablename__ = "conversations"
    __table_args__ = (
        Index("ix_conversations_tenant_status", "tenant_id", "status"),
        Index("ix_conversations_tenant_created", "tenant_id", "created_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    store_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("stores.id"))
    session_id: Mapped[str] = mapped_column(String(64), index=True)
    customer_id: Mapped[str | None] = mapped_column(String(128), index=True)
    status: Mapped[str] = mapped_column(String(16), default="open")  # open|resolved|escalated
    channel: Mapped[str] = mapped_column(String(32), default="chat_widget")
    escalated: Mapped[bool] = mapped_column(Boolean, default=False)
    last_intent: Mapped[str | None] = mapped_column(String(64))
    last_agent_key: Mapped[str | None] = mapped_column(String(64))
    last_model_config_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("model_configs.id"))
    token_usage: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    settings: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    messages: Mapped[list[ConversationMessage]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", lazy="selectin"
    )


class ConversationMessage(Base, UUIDPkMixin, TimestampMixin):
    """A single message in a conversation."""

    __tablename__ = "conversation_messages"
    __table_args__ = (Index("ix_messages_conversation_created", "conversation_id", "created_at"),)

    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("conversations.id"), index=True)
    role: Mapped[str] = mapped_column(String(16))  # customer|assistant|system|tool
    content: Mapped[str] = mapped_column(Text)
    intent: Mapped[str | None] = mapped_column(String(64))
    agent_key: Mapped[str | None] = mapped_column(String(64))
    model_config_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("model_configs.id"))
    tokens_in: Mapped[int | None] = mapped_column(Integer)
    tokens_out: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    guardrail_flags: Mapped[list[str]] = mapped_column(JSON, default=list)
    feedback: Mapped[str | None] = mapped_column(String(16))  # positive|negative

    conversation: Mapped[Conversation] = relationship(back_populates="messages")


class ConversationSummary(Base, UUIDPkMixin, TimestampMixin):
    """Rolling summary of a long conversation (memory management)."""

    __tablename__ = "conversation_summaries"

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id"), index=True, unique=True
    )
    summary: Mapped[str] = mapped_column(Text)
    covered_message_count: Mapped[int] = mapped_column(Integer, default=0)
    tokens_used: Mapped[int | None] = mapped_column(Integer)


class ToolExecution(Base, UUIDPkMixin, TimestampMixin):
    """Audit record for every tool invocation (AI or human triggered)."""

    __tablename__ = "tool_executions"
    __table_args__ = (Index("ix_tool_exec_tenant_created", "tenant_id", "created_at"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("conversations.id"))
    tool_name: Mapped[str] = mapped_column(String(128), index=True)
    input_payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    output_payload: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(
        String(16), default="pending"
    )  # pending|success|failed|blocked
    error_message: Mapped[str | None] = mapped_column(Text)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    triggered_by: Mapped[str] = mapped_column(String(16), default="agent")  # agent|human|system
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SupportTicket(Base, UUIDPkMixin, TimestampMixin):
    """Human-escalated support ticket."""

    __tablename__ = "support_tickets"

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("conversations.id"))
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(16), default="normal")  # low|normal|high|critical
    team: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)
    external_ticket_id: Mapped[str | None] = mapped_column(String(128))
    created_by_agent: Mapped[bool] = mapped_column(Boolean, default=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CustomerFeedback(Base, UUIDPkMixin, TimestampMixin):
    """Explicit customer feedback on an assistant response."""

    __tablename__ = "customer_feedback"

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("conversations.id"), index=True)
    message_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("conversation_messages.id"))
    rating: Mapped[int] = mapped_column(Integer)  # -1 | 1 (thumbs)
    comment: Mapped[str | None] = mapped_column(Text)
    rated_model_config_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("model_configs.id"))
    rated_agent_key: Mapped[str | None] = mapped_column(String(64))
    overall_score: Mapped[float | None] = mapped_column(Float)
