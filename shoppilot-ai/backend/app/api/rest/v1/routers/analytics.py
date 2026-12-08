"""Analytics endpoints — real SQL aggregates for the overview dashboard."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from app.api.dependencies import DbDep, PrincipalDep, require_permission
from app.core.exceptions import AuthorizationError
from app.core.rbac import PermissionCode
from database.models import (
    Conversation,
    ConversationMessage,
    SupportTicket,
    ToolExecution,
)

router = APIRouter(prefix="/analytics", tags=["Analytics"])

analytics_read = require_permission(PermissionCode.ANALYTICS_READ)


def _tenant(principal: PrincipalDep) -> uuid.UUID:
    """Resolve tenant scope."""
    if principal.tenant_id is None:
        raise AuthorizationError("Platform admins must operate within a tenant context.")
    return principal.tenant_id


@router.get("/overview", dependencies=[Depends(analytics_read)])
async def overview(principal: PrincipalDep, db: DbDep) -> dict[str, Any]:
    """Overview dashboard metrics (all real aggregates)."""
    tenant_id = _tenant(principal)
    now = datetime.now(UTC)
    day_ago = now - timedelta(days=1)

    conversations_total = int(
        (
            await db.execute(
                select(func.count())
                .select_from(Conversation)
                .where(Conversation.tenant_id == tenant_id)
            )
        ).scalar_one()
    )
    conversations_active = int(
        (
            await db.execute(
                select(func.count())
                .select_from(Conversation)
                .where(
                    Conversation.tenant_id == tenant_id,
                    Conversation.status == "open",
                    Conversation.created_at >= day_ago,
                )
            )
        ).scalar_one()
    )
    escalated = int(
        (
            await db.execute(
                select(func.count())
                .select_from(Conversation)
                .where(
                    Conversation.tenant_id == tenant_id,
                    Conversation.escalated.is_(True),
                )
            )
        ).scalar_one()
    )
    messages_24h = int(
        (
            await db.execute(
                select(func.count())
                .select_from(ConversationMessage)
                .join(Conversation, ConversationMessage.conversation_id == Conversation.id)
                .where(
                    Conversation.tenant_id == tenant_id,
                    ConversationMessage.role == "assistant",
                    ConversationMessage.created_at >= day_ago,
                )
            )
        ).scalar_one()
    )
    tokens_in, tokens_out = (
        await db.execute(
            select(
                func.coalesce(func.sum(ConversationMessage.tokens_in), 0),
                func.coalesce(func.sum(ConversationMessage.tokens_out), 0),
            )
            .join(Conversation, ConversationMessage.conversation_id == Conversation.id)
            .where(Conversation.tenant_id == tenant_id)
        )
    ).one()
    avg_latency = (
        await db.execute(
            select(func.avg(ConversationMessage.latency_ms))
            .join(Conversation, ConversationMessage.conversation_id == Conversation.id)
            .where(Conversation.tenant_id == tenant_id, ConversationMessage.role == "assistant")
        )
    ).scalar_one()
    tool_total = int(
        (
            await db.execute(
                select(func.count())
                .select_from(ToolExecution)
                .where(ToolExecution.tenant_id == tenant_id)
            )
        ).scalar_one()
    )
    tool_success = int(
        (
            await db.execute(
                select(func.count())
                .select_from(ToolExecution)
                .where(ToolExecution.tenant_id == tenant_id, ToolExecution.status == "success")
            )
        ).scalar_one()
    )
    tool_blocked = int(
        (
            await db.execute(
                select(func.count())
                .select_from(ToolExecution)
                .where(ToolExecution.tenant_id == tenant_id, ToolExecution.status == "blocked")
            )
        ).scalar_one()
    )
    tickets_open = int(
        (
            await db.execute(
                select(func.count())
                .select_from(SupportTicket)
                .where(SupportTicket.tenant_id == tenant_id, SupportTicket.status == "open")
            )
        ).scalar_one()
    )
    agent_usage_rows = (
        await db.execute(
            select(ConversationMessage.agent_key, func.count())
            .join(Conversation, ConversationMessage.conversation_id == Conversation.id)
            .where(
                Conversation.tenant_id == tenant_id,
                ConversationMessage.role == "assistant",
                ConversationMessage.agent_key.is_not(None),
            )
            .group_by(ConversationMessage.agent_key)
        )
    ).all()

    total_tokens = int(tokens_in or 0) + int(tokens_out or 0)
    resolution_rate = (
        round(100.0 * (conversations_total - escalated) / conversations_total, 1)
        if conversations_total
        else 0.0
    )
    escalation_rate = (
        round(100.0 * escalated / conversations_total, 1) if conversations_total else 0.0
    )
    tool_success_rate = round(100.0 * tool_success / tool_total, 1) if tool_total else 0.0

    # Daily message counts for the 7-day trend chart.
    week_ago = now - timedelta(days=7)
    trend_rows = (
        await db.execute(
            select(
                func.date(ConversationMessage.created_at),
                func.count(),
            )
            .join(Conversation, ConversationMessage.conversation_id == Conversation.id)
            .where(
                Conversation.tenant_id == tenant_id,
                ConversationMessage.created_at >= week_ago,
            )
            .group_by(func.date(ConversationMessage.created_at))
            .order_by(func.date(ConversationMessage.created_at))
        )
    ).all()

    return {
        "conversations_total": conversations_total,
        "conversations_active_24h": conversations_active,
        "escalated_conversations": escalated,
        "resolution_rate": resolution_rate,
        "escalation_rate": escalation_rate,
        "assistant_messages_24h": messages_24h,
        "tokens_in": int(tokens_in or 0),
        "tokens_out": int(tokens_out or 0),
        "tokens_total": total_tokens,
        "avg_latency_ms": int(avg_latency or 0),
        "tool_executions_total": tool_total,
        "tool_success_rate": tool_success_rate,
        "tool_blocked": tool_blocked,
        "open_tickets": tickets_open,
        "agent_usage": [
            {"agent": agent or "unknown", "count": int(count)} for agent, count in agent_usage_rows
        ],
        "daily_messages": [{"date": str(day), "messages": int(count)} for day, count in trend_rows],
    }
