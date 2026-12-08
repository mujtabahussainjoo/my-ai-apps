"""Observability endpoints — metric snapshots + dependency health."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app.api.dependencies import DbDep, PrincipalDep, require_permission
from app.core.rbac import PermissionCode
from observability.health import dependency_snapshot
from observability.metrics import snapshot

router = APIRouter(prefix="/observability", tags=["Observability"])

observability_read = require_permission(PermissionCode.ANALYTICS_READ)


@router.get("/snapshot", dependencies=[Depends(observability_read)])
async def observability_snapshot(principal: PrincipalDep, db: DbDep) -> dict[str, Any]:
    """Structured metric snapshot + dependency health for the admin UI."""
    _ = principal
    return {
        "families": snapshot(),
        "health": await dependency_snapshot(db),
    }
