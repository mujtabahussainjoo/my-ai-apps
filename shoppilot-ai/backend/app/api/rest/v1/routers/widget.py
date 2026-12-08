"""Public chat-widget API (key-authenticated, customer-facing).

Auth: ``X-Widget-Key`` header carrying the store's public widget key. The key
resolves the tenant/store — no admin session required. Customer PII in chat
flows through the same guardrails as everything else.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated, Any

import structlog
from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.exceptions import AuthenticationError, NotFoundError
from database.models import Conversation, ConversationMessage, CustomerFeedback, Store
from database.session import get_db

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/widget", tags=["Chat Widget"])

DbSessionDep = get_db  # used via Depends below


@dataclass
class WidgetContext:
    """Resolved widget identity for one request."""

    store: Store
    tenant_id: uuid.UUID
    store_id: uuid.UUID


async def get_widget_context(
    x_widget_key: str | None = Header(default=None),
    db: Any = Depends(get_db),
) -> WidgetContext:
    """Resolve the store from the widget key (auth for all widget endpoints)."""
    if not x_widget_key or not x_widget_key.startswith("wpk_"):
        raise AuthenticationError("Missing or invalid widget key.")
    store = (
        await db.execute(
            select(Store).where(
                Store.widget_public_key == x_widget_key,
                Store.is_active.is_(True),
                Store.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if store is None:
        raise AuthenticationError("Unknown widget key.")
    return WidgetContext(store=store, tenant_id=store.tenant_id, store_id=store.id)


WidgetDep = Annotated[WidgetContext, Depends(get_widget_context)]


class WidgetConfigOut(BaseModel):
    """Public branding configuration (no secrets)."""

    store_name: str
    primary_color: str
    welcome_message: str
    agent_name: str
    conversation_starters: list[str]


class WidgetChatRequest(BaseModel):
    """One customer turn from the widget."""

    session_id: str = Field(min_length=6, max_length=64)
    message: str = Field(min_length=1, max_length=4000)
    customer_id: str | None = Field(default=None, max_length=128)
    details: dict[str, str] | None = None


class WidgetFeedbackRequest(BaseModel):
    """Customer feedback on an assistant message."""

    session_id: str = Field(min_length=6, max_length=64)
    message_id: uuid.UUID | None = None
    rating: int = Field(ge=-1, le=1)
    comment: str | None = Field(default=None, max_length=2000)


DEFAULT_CONVERSATION_STARTERS = [
    "Track my order",
    "Find products",
    "What is your return policy?",
    "Shipping information",
]


def _branding(store: Store) -> dict[str, Any]:
    """Branding from store settings with sane defaults."""
    settings: dict[str, Any] = store.settings or {}
    widget_settings: dict[str, Any] = settings.get("widget", {}) or {}
    starters = widget_settings.get("conversation_starters")
    if isinstance(starters, list) and starters:
        starters = [str(s) for s in starters]
    else:
        starters = list(DEFAULT_CONVERSATION_STARTERS)
    return {
        "store_name": store.name,
        "primary_color": str(widget_settings.get("primary_color", "#4f46e5")),
        "welcome_message": str(
            widget_settings.get("welcome_message", "Hi! How can we help you today?")
        ),
        "agent_name": str(widget_settings.get("agent_name", "ShopPilot Assistant")),
        "conversation_starters": starters,
    }


@router.get("/config", response_model=WidgetConfigOut)
async def widget_config(ctx: WidgetDep) -> WidgetConfigOut:
    """Branding configuration for the widget."""
    branding = _branding(ctx.store)
    return WidgetConfigOut(**branding)


async def _event(stream: AsyncIterator[tuple[str, dict[str, Any]]]) -> AsyncIterator[bytes]:
    """Format SSE frames."""
    async for event, payload in stream:
        yield f"event: {event}\ndata: {json.dumps(payload)}\n\n".encode()


@router.post("/chat")
async def widget_chat(
    payload: WidgetChatRequest,
    request: Request,
    ctx: WidgetDep,
    db: Any = Depends(get_db),
) -> StreamingResponse:
    """Run one turn and stream the validated response (SSE).

    Events: ``meta`` (intent/agent), ``delta`` (content chunks), ``done``
    (message_id, usage, citations), ``error``.

    Pure-ASGI middleware keeps ``get_db`` open until the stream completes, so
    the request-scoped transaction commits after streaming.
    """
    from app.core.exceptions import AppError
    from app.services.chat_service import ChatService

    async def stream() -> AsyncIterator[bytes]:
        try:
            result = await ChatService(db).run_turn(
                tenant_id=ctx.tenant_id,
                session_id=payload.session_id,
                message=payload.message,
                customer_id=payload.customer_id,
                store_id=ctx.store_id,
                details=payload.details,
            )
            # FastAPI does not run yield-dependency teardown after streaming
            # responses finish, so commit inside the stream while the session
            # is alive.
            await db.commit()
        except AppError as exc:
            await db.rollback()
            error_payload = {"code": exc.code, "message": exc.message}
            yield f"event: error\ndata: {json.dumps(error_payload)}\n\n".encode()
            return

        meta_payload = {"intent": result.get("intent"), "agent_key": result.get("agent_key")}
        yield f"event: meta\ndata: {json.dumps(meta_payload)}\n\n".encode()

        response_text = result.get("response", "")
        chunk_size = 48
        for i in range(0, len(response_text), chunk_size):
            delta_payload = {"text": response_text[i : i + chunk_size]}
            yield f"event: delta\ndata: {json.dumps(delta_payload)}\n\n".encode()

        yield (
            "event: done\ndata: "
            + json.dumps(
                {
                    "message_id": result.get("assistant_message_id"),
                    "conversation_id": result.get("conversation_id"),
                    "citations": result.get("citations", []),
                    "escalated": result.get("escalated"),
                    "required_details": result.get("required_details", []),
                    "suggestions": result.get("suggestions", []),
                    "tokens_in": result.get("tokens_in", 0),
                    "tokens_out": result.get("tokens_out", 0),
                }
            )
            + "\n\n"
        ).encode()

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _last_assistant_message_id(db: Any, session_id: str, tenant_id: uuid.UUID) -> str | None:
    """Resolve the assistant message id for feedback attribution."""
    conversation = (
        (
            await db.execute(
                select(Conversation).where(
                    Conversation.tenant_id == tenant_id,
                    Conversation.session_id == session_id,
                    Conversation.status != "closed",
                )
            )
        )
        .scalars()
        .first()
    )
    if conversation is None:
        return None
    message = (
        (
            await db.execute(
                select(ConversationMessage)
                .where(
                    ConversationMessage.conversation_id == conversation.id,
                    ConversationMessage.role == "assistant",
                )
                .order_by(ConversationMessage.created_at.desc())
            )
        )
        .scalars()
        .first()
    )
    return str(message.id) if message else None


@router.get("/conversations/{session_id}")
async def widget_history(
    session_id: str, ctx: WidgetDep, db: Any = Depends(get_db)
) -> dict[str, Any]:
    """Session history for the widget (tenant ownership via widget key)."""
    conversation = (
        (
            await db.execute(
                select(Conversation).where(
                    Conversation.tenant_id == ctx.tenant_id,
                    Conversation.store_id == ctx.store_id,
                    Conversation.session_id == session_id,
                )
            )
        )
        .scalars()
        .first()
    )
    if conversation is None:
        return {"messages": []}
    messages = (
        (
            await db.execute(
                select(ConversationMessage)
                .where(ConversationMessage.conversation_id == conversation.id)
                .order_by(ConversationMessage.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    return {
        "conversation_id": str(conversation.id),
        "messages": [
            {
                "id": str(m.id),
                "role": m.role,
                "content": m.content,
                "created_at": m.created_at.isoformat(),
            }
            for m in messages
        ],
    }


@router.post("/feedback", status_code=201)
async def widget_feedback(
    payload: WidgetFeedbackRequest, ctx: WidgetDep, db: Any = Depends(get_db)
) -> dict[str, Any]:
    """Customer feedback on an assistant response."""
    conversation = (
        (
            await db.execute(
                select(Conversation).where(
                    Conversation.tenant_id == ctx.tenant_id,
                    Conversation.store_id == ctx.store_id,
                    Conversation.session_id == payload.session_id,
                )
            )
        )
        .scalars()
        .first()
    )
    if conversation is None:
        raise NotFoundError("Conversation not found for this session.")
    message_id = None
    if payload.message_id:
        message = await db.get(ConversationMessage, payload.message_id)
        if message is not None and message.conversation_id == conversation.id:
            message_id = message.id
            message.feedback = "positive" if payload.rating > 0 else "negative"
    feedback = CustomerFeedback(
        tenant_id=ctx.tenant_id,
        conversation_id=conversation.id,
        message_id=message_id,
        rating=payload.rating,
        comment=payload.comment,
    )
    db.add(feedback)
    await db.flush()
    logger.info("widget.feedback", store_id=str(ctx.store_id), rating=payload.rating)
    return {"ok": True}
