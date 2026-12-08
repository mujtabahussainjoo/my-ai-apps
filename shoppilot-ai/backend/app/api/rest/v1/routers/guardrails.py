"""Guardrail policy endpoints (effective policy + update)."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.ai.guardrails.policy_enforcement import GuardrailPolicyService
from app.api.dependencies import DbDep, PrincipalDep, require_permission
from app.core.exceptions import AuthorizationError
from app.core.rbac import PermissionCode
from database.models import GuardrailPolicy

router = APIRouter(prefix="/guardrails", tags=["Guardrails"])

guardrails_read = require_permission(PermissionCode.GUARDRAILS_READ)
guardrails_write = require_permission(PermissionCode.GUARDRAILS_WRITE)


def _tenant(principal: PrincipalDep) -> uuid.UUID:
    """Resolve the tenant scope."""
    if principal.tenant_id is None:
        raise AuthorizationError("Platform admins must operate within a tenant context.")
    return principal.tenant_id


@router.get("/policy", dependencies=[Depends(guardrails_read)])
async def get_policy(principal: PrincipalDep, db: DbDep) -> dict[str, Any]:
    """The tenant's effective guardrail policy (merged over defaults)."""
    policy = await GuardrailPolicyService(db).effective_policy(_tenant(principal))
    return {"policy": policy}


@router.put("/policy", dependencies=[Depends(guardrails_write)])
async def update_policy(
    payload: dict[str, Any], principal: PrincipalDep, db: DbDep
) -> dict[str, Any]:
    """Upsert the tenant's guardrail policy rules."""
    tenant_id = _tenant(principal)
    row = (
        await db.execute(
            select(GuardrailPolicy).where(
                GuardrailPolicy.tenant_id == tenant_id,
                GuardrailPolicy.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if row is None:
        row = GuardrailPolicy(tenant_id=tenant_id, name="default", rules=payload.get("policy", {}))
        db.add(row)
    else:
        row.rules = payload.get("policy", row.rules or {})
    await db.flush()
    effective = await GuardrailPolicyService(db).effective_policy(tenant_id)
    return {"policy": effective, "updated": True}


@router.get("/events", dependencies=[Depends(guardrails_read)])
async def guardrail_events(principal: PrincipalDep, db: DbDep) -> dict[str, object]:
    """Recent guardrail flags from conversation messages."""
    from database.models import Conversation, ConversationMessage

    tenant_id = _tenant(principal)
    rows = (
        (
            await db.execute(
                select(ConversationMessage)
                .join(Conversation, ConversationMessage.conversation_id == Conversation.id)
                .where(
                    Conversation.tenant_id == tenant_id,
                    ConversationMessage.guardrail_flags != [],
                )
                .order_by(ConversationMessage.created_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    return {
        "items": [
            {
                "message_id": str(m.id),
                "conversation_id": str(m.conversation_id),
                "flags": m.guardrail_flags or [],
                "role": m.role,
                "created_at": m.created_at.isoformat(),
            }
            for m in rows
        ],
        "total": len(rows),
    }
