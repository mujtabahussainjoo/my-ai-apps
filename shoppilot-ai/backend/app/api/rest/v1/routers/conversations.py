"""Conversation monitoring endpoints (tenant-scoped)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.dependencies import DbDep, PrincipalDep, require_permission
from app.core.exceptions import AuthorizationError, NotFoundError, ValidationFailedError
from app.core.rbac import PermissionCode
from database.models import Conversation, ConversationMessage

router = APIRouter(prefix="/conversations", tags=["Conversations"])

conversations_read = require_permission(PermissionCode.CONVERSATIONS_READ)
conversations_write = require_permission(PermissionCode.CONVERSATIONS_WRITE)


class ConversationOut(BaseModel):
    """Conversation summary row."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    store_id: uuid.UUID | None
    session_id: str
    customer_id: str | None
    status: str
    escalated: bool
    last_intent: str | None
    last_agent_key: str | None
    token_usage: dict[str, object]
    created_at: str


class MessageOut(BaseModel):
    """A conversation message."""

    id: uuid.UUID
    role: str
    content: str
    intent: str | None
    agent_key: str | None
    tokens_in: int | None
    tokens_out: int | None
    latency_ms: int | None
    created_at: str


def _tenant_scope(principal: PrincipalDep) -> uuid.UUID:
    """Non-platform-admins are scoped to their tenant."""
    if principal.tenant_id is None:
        raise AuthorizationError("Platform admins must browse within a tenant context.")
    return principal.tenant_id


@router.get("", response_model=dict[str, object], dependencies=[Depends(conversations_read)])
async def list_conversations(
    principal: PrincipalDep,
    db: DbDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    status: str | None = Query(default=None),
    escalated: bool | None = Query(default=None),
) -> dict[str, object]:
    """Paginate the tenant's conversations with filters."""
    tenant_id = _tenant_scope(principal)
    conditions = [
        Conversation.tenant_id == tenant_id,
        Conversation.deleted_at.is_(None),
    ]
    if status:
        conditions.append(Conversation.status == status)
    if escalated is not None:
        conditions.append(Conversation.escalated == escalated)
    total = (
        await db.execute(select(func.count()).select_from(Conversation).where(*conditions))
    ).scalar_one()
    rows = (
        (
            await db.execute(
                select(Conversation)
                .where(*conditions)
                .order_by(Conversation.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    items = [
        ConversationOut(
            id=c.id,
            tenant_id=c.tenant_id,
            store_id=c.store_id,
            session_id=c.session_id,
            customer_id=c.customer_id,
            status=c.status,
            escalated=c.escalated,
            last_intent=c.last_intent,
            last_agent_key=c.last_agent_key,
            token_usage=c.token_usage or {},
            created_at=c.created_at.isoformat(),
        ).model_dump()
        for c in rows
    ]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get(
    "/{conversation_id}",
    response_model=dict[str, object],
    dependencies=[Depends(conversations_read)],
)
async def get_conversation(
    conversation_id: uuid.UUID, principal: PrincipalDep, db: DbDep
) -> dict[str, object]:
    """Full conversation with messages (tenant ownership enforced)."""
    tenant_id = _tenant_scope(principal)
    conversation = (
        await db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if conversation is None or conversation.tenant_id != tenant_id:
        raise NotFoundError("Conversation not found.")
    messages = (
        (
            await db.execute(
                select(ConversationMessage)
                .where(ConversationMessage.conversation_id == conversation_id)
                .order_by(ConversationMessage.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    return {
        "id": str(conversation.id),
        "session_id": conversation.session_id,
        "status": conversation.status,
        "escalated": conversation.escalated,
        "token_usage": conversation.token_usage or {},
        "messages": [
            MessageOut(
                id=m.id,
                role=m.role,
                content=m.content,
                intent=m.intent,
                agent_key=m.agent_key,
                tokens_in=m.tokens_in,
                tokens_out=m.tokens_out,
                latency_ms=m.latency_ms,
                created_at=m.created_at.isoformat(),
            ).model_dump()
            for m in messages
        ],
    }


@router.delete(
    "/{conversation_id}",
    status_code=204,
    dependencies=[Depends(conversations_write)],
)
async def delete_conversation(
    conversation_id: uuid.UUID, principal: PrincipalDep, db: DbDep
) -> Response:
    """Soft-delete a conversation (hidden from the list; audit rows retained)."""
    tenant_id = _tenant_scope(principal)
    conversation = (
        await db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.tenant_id == tenant_id,
                Conversation.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if conversation is None:
        raise NotFoundError("Conversation not found.")
    from datetime import UTC, datetime

    conversation.deleted_at = datetime.now(UTC)
    conversation.status = "deleted"
    await db.flush()
    return Response(status_code=204)


@router.post(
    "/delete-bulk",
    response_model=dict[str, object],
    dependencies=[Depends(conversations_write)],
)
async def delete_conversations_bulk(
    payload: dict[str, object], principal: PrincipalDep, db: DbDep
) -> dict[str, object]:
    """Soft-delete many conversations at once (tenant-scoped, idempotent)."""
    tenant_id = _tenant_scope(principal)
    raw_ids = payload.get("ids")
    if not isinstance(raw_ids, list):
        raise ValidationFailedError('Body must be {"ids": [<uuid>, ...]}.')
    ids: list[uuid.UUID] = []
    for raw in raw_ids:
        try:
            ids.append(uuid.UUID(str(raw)))
        except ValueError as exc:
            raise ValidationFailedError(f"Invalid id: {raw}") from exc
    if not ids:
        return {"deleted": 0}

    rows = (
        (
            await db.execute(
                select(Conversation).where(
                    Conversation.id.in_(ids),
                    Conversation.tenant_id == tenant_id,
                    Conversation.deleted_at.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    for conversation in rows:
        conversation.deleted_at = now
        conversation.status = "deleted"
    await db.flush()
    return {"deleted": len(rows), "requested": len(ids)}
