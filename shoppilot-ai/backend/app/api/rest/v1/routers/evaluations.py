"""Evaluation endpoints — datasets, runs and reports (spec §17)."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.dependencies import DbDep, PrincipalDep, require_permission
from app.core.exceptions import AuthorizationError
from app.core.rbac import PermissionCode
from app.services.evaluation_service import EvaluationService

router = APIRouter(prefix="/evaluations", tags=["Evaluations"])

evaluations_read = require_permission(PermissionCode.EVALUATIONS_READ)
evaluations_write = require_permission(PermissionCode.EVALUATIONS_WRITE)


def _tenant(principal: PrincipalDep) -> uuid.UUID:
    """Resolve the tenant scope."""
    if principal.tenant_id is None:
        raise AuthorizationError("Platform admins must operate within a tenant context.")
    return principal.tenant_id


class RunCreateRequest(BaseModel):
    """Request to start one evaluation run."""

    dataset_id: str


def _dataset_out(row: Any) -> dict[str, Any]:
    """Serialize a dataset row."""
    return {
        "id": str(row.id),
        "name": row.name,
        "category": row.category,
        "version": row.version,
        "case_count": len(row.cases or []),
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _run_out(row: Any) -> dict[str, Any]:
    """Serialize a run row."""
    configuration = row.configuration or {}
    return {
        "id": str(row.id),
        "dataset_id": str(row.dataset_id),
        "status": row.status,
        "category": configuration.get("category"),
        "started_at": row.started_at.isoformat() if row.started_at else None,
        "completed_at": row.completed_at.isoformat() if row.completed_at else None,
        "gate_passed": (configuration.get("gate") or {}).get("passed"),
    }


@router.get("/datasets", dependencies=[Depends(evaluations_read)])
async def list_datasets(principal: PrincipalDep, db: DbDep) -> dict[str, Any]:
    """All evaluation datasets for the tenant."""
    rows = await EvaluationService(db).list_datasets(_tenant(principal))
    return {"datasets": [_dataset_out(row) for row in rows]}


@router.post("/datasets/sync", dependencies=[Depends(evaluations_write)])
async def sync_datasets(principal: PrincipalDep, db: DbDep) -> dict[str, Any]:
    """Ingest the built-in YAML datasets (idempotent upsert)."""
    synced = await EvaluationService(db).sync_builtin_datasets(
        _tenant(principal), created_by=principal.user_id
    )
    return {"synced": synced}


@router.post("/runs", dependencies=[Depends(evaluations_write)])
async def create_run(
    payload: RunCreateRequest, principal: PrincipalDep, db: DbDep
) -> dict[str, Any]:
    """Execute a dataset run and return the report (inline execution)."""
    try:
        dataset_id = uuid.UUID(payload.dataset_id)
    except ValueError as exc:
        from app.core.exceptions import ValidationFailedError

        raise ValidationFailedError("dataset_id must be a UUID.") from exc
    report = await EvaluationService(db).create_run(
        tenant_id=_tenant(principal),
        dataset_id=dataset_id,
        triggered_by=principal.user_id,
    )
    return report


@router.get("/runs", dependencies=[Depends(evaluations_read)])
async def list_runs(principal: PrincipalDep, db: DbDep) -> dict[str, Any]:
    """Recent evaluation runs."""
    rows = await EvaluationService(db).list_runs(_tenant(principal))
    return {"runs": [_run_out(row) for row in rows]}


@router.get("/runs/{run_id}", dependencies=[Depends(evaluations_read)])
async def get_run(run_id: str, principal: PrincipalDep, db: DbDep) -> dict[str, Any]:
    """One run with its persisted results."""
    try:
        parsed = uuid.UUID(run_id)
    except ValueError as exc:
        from app.core.exceptions import ValidationFailedError

        raise ValidationFailedError("run_id must be a UUID.") from exc
    run, results = await EvaluationService(db).get_run(_tenant(principal), parsed)
    return {
        "run": _run_out(run),
        "results": [
            {
                "case_id": row.case_id,
                "metric": row.metric,
                "score": row.score,
                "passed": row.passed,
                "details": row.details,
            }
            for row in results
        ],
    }
