"""Chat endpoints — run one orchestration turn (authenticated principals).

The public, key-authenticated widget access lands in Phase 8; this endpoint
powers the admin dashboard's agent-testing and conversation monitoring.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.dependencies import DbDep, PrincipalDep, require_permission
from app.core.exceptions import AuthorizationError
from app.core.rbac import PermissionCode
from app.services.chat_service import ChatService

router = APIRouter(prefix="/chat", tags=["Chat"])

chat_use = require_permission(PermissionCode.CONVERSATIONS_READ)


class ChatTurnRequest(BaseModel):
    """One customer turn."""

    session_id: str = Field(min_length=6, max_length=64)
    message: str = Field(min_length=1, max_length=4000)
    customer_id: str | None = Field(default=None, max_length=128)
    store_id: uuid.UUID | None = None


@router.post("", status_code=200, dependencies=[Depends(chat_use)])
async def chat_turn(
    payload: ChatTurnRequest, principal: PrincipalDep, db: DbDep
) -> dict[str, object]:
    """Run one orchestration turn for the caller's tenant."""
    if principal.tenant_id is None:
        raise AuthorizationError("Platform admins must test agents within a tenant context.")
    return await ChatService(db).run_turn(
        tenant_id=principal.tenant_id,
        session_id=payload.session_id,
        message=payload.message,
        customer_id=payload.customer_id,
        store_id=payload.store_id,
    )
