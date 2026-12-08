"""Magento Chatbot bridge — implements the MyCommerce AI service contract.

Magento's ``MyCommerce_Chatbot`` module POSTs server-to-server JSON:
``{message, conversation_id, history, context}`` with an optional
``Authorization: Bearer <key>``. We accept a store widget key as the Bearer
token, run the full orchestration (guardrails + agents + Magento tools), and
answer with ``{reply, suggestions, conversation_id, handoff}``.

Contract: docs in the my-commerce repo (chatbot-ai-contract.md). The contract
requires HTTP 200 with a usable ``reply`` whenever possible — a blocked or
failed turn returns a polite reply instead of an error status, so the
storefront widget degrades gracefully.
"""

from __future__ import annotations

import uuid
from typing import Any

import structlog
from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import GuardrailBlockedError
from app.services.chat_service import ChatService
from database.models import Store
from database.session import get_db

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/chatbot", tags=["Magento Chatbot Bridge"])

DEFAULT_SUGGESTIONS = ["Track my order", "Shipping information", "Returns policy"]

BLOCKED_REPLY = (
    "I can't respond to that request because it violates the content policy. "
    "Please rephrase your question."
)


class ChatbotBridgeRequest(BaseModel):
    """Magento → AI service request (chatbot-ai-contract.md)."""

    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str = Field(default="", max_length=64)
    history: list[dict[str, Any]] = Field(default_factory=list)
    context: dict[str, Any] = Field(default_factory=dict)
    details: dict[str, str] | None = None


async def _resolve_store(
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> Store | None:
    """Resolve the store from ``Authorization: Bearer <widget_key>``."""
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    key = authorization.split(" ", 1)[1].strip()
    if not key.startswith("wpk_"):
        return None
    return (
        await db.execute(
            select(Store).where(
                Store.widget_public_key == key,
                Store.is_active.is_(True),
                Store.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()


@router.post("/message")
async def chatbot_message(
    payload: ChatbotBridgeRequest,
    request: Request,
    store: Store | None = Depends(_resolve_store),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Answer a Magento storefront chat turn (200 + reply, per contract)."""
    if store is None:
        # Unknown/missing key: contract says non-2xx triggers the Magento
        # fallback — fail closed so a rogue key never gets AI answers.
        logger.warning("chatbot_bridge.unauthorized")
        from app.core.exceptions import AuthenticationError

        raise AuthenticationError("Missing or invalid API key.")

    tenant_id = store.tenant_id
    conversation_id = payload.conversation_id or uuid.uuid4().hex
    session_id = f"mcom-{conversation_id}"[:64]

    logger.info(
        "chatbot_bridge.turn",
        conversation_id=conversation_id,
        store_id=str(store.id),
        customer_logged_in=bool(payload.context.get("customer_logged_in")),
    )
    required_details: list[dict[str, Any]] = []
    suggestions: list[str] = []
    try:
        # Logged-in Magento customers: identity comes from the storefront
        # context (never from client-submitted account data alone). Accept
        # both flat and nested ``customer`` shapes.
        context = payload.context if isinstance(payload.context, dict) else {}
        raw_customer = context.get("customer")
        nested: dict[str, Any] = raw_customer if isinstance(raw_customer, dict) else {}
        raw_id = context.get("customer_id") or nested.get("id")
        raw_email = context.get("customer_email") or nested.get("email")
        customer_id = str(raw_id) if raw_id else None
        customer_email = str(raw_email).strip().lower() if raw_email else None
        result = await ChatService(db).run_turn(
            tenant_id=tenant_id,
            session_id=session_id,
            message=payload.message,
            customer_id=customer_id,
            customer_email=customer_email,
            store_id=store.id,
            details=payload.details,
        )
        await db.commit()
        reply = result.get("response") or "I could not process that request. Please try again."
        escalated = bool(result.get("escalated"))
        required_details = list(result.get("required_details") or [])
        # Structured suggestions → the storefront contract expects labels.
        suggestions = [
            s["label"] if isinstance(s, dict) else str(s)
            for s in (result.get("suggestions") or [])
        ]
    except GuardrailBlockedError:
        await db.rollback()
        reply = BLOCKED_REPLY
        escalated = False
    except Exception as exc:  # noqa: BLE001 — contract requires a graceful reply
        await db.rollback()
        logger.warning("chatbot_bridge.error", error=str(exc))
        reply = "I'm having trouble right now. Please try again in a moment."
        escalated = False

    return {
        "reply": reply,
        "suggestions": suggestions or DEFAULT_SUGGESTIONS,
        "conversation_id": conversation_id,
        "handoff": escalated,
        "required_details": required_details,
    }
