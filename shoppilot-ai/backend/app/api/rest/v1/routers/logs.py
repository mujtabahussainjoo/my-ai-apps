"""Log endpoints — tool execution + audit browsing (real persisted data)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, select

from app.api.dependencies import DbDep, PrincipalDep, require_permission
from app.core.exceptions import AuthorizationError, NotFoundError, ValidationFailedError
from app.core.rbac import PermissionCode
from database.models import AuditLog, ToolExecution

router = APIRouter(prefix="/logs", tags=["Logs"])

logs_read = require_permission(PermissionCode.LOGS_READ)
logs_write = require_permission(PermissionCode.LOGS_WRITE)


def _tenant(principal: PrincipalDep) -> uuid.UUID:
    """Resolve tenant scope."""
    if principal.tenant_id is None:
        raise AuthorizationError("Platform admins must operate within a tenant context.")
    return principal.tenant_id


@router.get("/tool-executions", dependencies=[Depends(logs_read)])
async def tool_executions(
    principal: PrincipalDep,
    db: DbDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    status: str | None = Query(default=None),
    tool_name: str | None = Query(default=None),
) -> dict[str, object]:
    """Tool execution audit trail."""
    tenant_id = _tenant(principal)
    conditions = [
        ToolExecution.tenant_id == tenant_id,
        ToolExecution.deleted_at.is_(None),
    ]
    if status:
        conditions.append(ToolExecution.status == status)
    if tool_name:
        conditions.append(ToolExecution.tool_name == tool_name)
    total = int(
        (
            await db.execute(select(func.count()).select_from(ToolExecution).where(*conditions))
        ).scalar_one()
    )
    rows = (
        (
            await db.execute(
                select(ToolExecution)
                .where(*conditions)
                .order_by(ToolExecution.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return {
        "items": [
            {
                "id": str(t.id),
                "tool_name": t.tool_name,
                "status": t.status,
                "error_message": t.error_message,
                "latency_ms": t.latency_ms,
                "triggered_by": t.triggered_by,
                "input": t.input_payload,
                "output": t.output_payload,
                "created_at": t.created_at.isoformat(),
            }
            for t in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/audit", dependencies=[Depends(logs_read)])
async def audit_logs(
    principal: PrincipalDep,
    db: DbDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> dict[str, object]:
    """Audit trail for configuration changes."""
    tenant_id = _tenant(principal)
    total = int(
        (
            await db.execute(
                select(func.count()).select_from(AuditLog).where(AuditLog.tenant_id == tenant_id)
            )
        ).scalar_one()
    )
    rows = (
        (
            await db.execute(
                select(AuditLog)
                .where(AuditLog.tenant_id == tenant_id)
                .order_by(AuditLog.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return {
        "items": [
            {
                "id": str(a.id),
                "action": a.action,
                "resource_type": a.resource_type,
                "resource_id": a.resource_id,
                "created_at": a.created_at.isoformat(),
            }
            for a in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.delete(
    "/tool-executions/{execution_id}",
    status_code=204,
    dependencies=[Depends(logs_write)],
)
async def delete_tool_execution(
    execution_id: uuid.UUID, principal: PrincipalDep, db: DbDep
) -> Response:
    """Soft-delete one tool execution row (hidden from the trail, audit retained)."""
    tenant_id = _tenant(principal)
    row = (
        await db.execute(
            select(ToolExecution).where(
                ToolExecution.id == execution_id,
                ToolExecution.tenant_id == tenant_id,
                ToolExecution.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Tool execution not found.")
    from datetime import UTC, datetime

    row.deleted_at = datetime.now(UTC)
    await db.flush()
    return Response(status_code=204)


@router.post(
    "/tool-executions/delete-bulk",
    response_model=dict[str, object],
    dependencies=[Depends(logs_write)],
)
async def delete_tool_executions_bulk(
    payload: dict[str, object], principal: PrincipalDep, db: DbDep
) -> dict[str, object]:
    """Soft-delete many tool execution rows at once (tenant-scoped)."""
    tenant_id = _tenant(principal)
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
        return {"deleted": 0, "requested": 0}

    rows = (
        (
            await db.execute(
                select(ToolExecution).where(
                    ToolExecution.id.in_(ids),
                    ToolExecution.tenant_id == tenant_id,
                    ToolExecution.deleted_at.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    for row in rows:
        row.deleted_at = now
    await db.flush()
    return {"deleted": len(rows), "requested": len(ids)}
