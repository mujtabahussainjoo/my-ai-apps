"""Fine-tuning endpoints — dataset export + external run tracking."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from app.api.dependencies import DbDep, PrincipalDep, require_permission
from app.core.exceptions import AuthorizationError, NotFoundError
from app.core.rbac import PermissionCode
from finetuning.dataset_export import DatasetExporter
from finetuning.runs import RunNotFoundError, RunRegistry

router = APIRouter(prefix="/finetuning", tags=["Fine-tuning"])

finetuning_read = require_permission(PermissionCode.FINETUNING_READ)
finetuning_write = require_permission(PermissionCode.FINETUNING_WRITE)


def _tenant(principal: PrincipalDep) -> Any:
    if principal.tenant_id is None:
        raise AuthorizationError("Platform admins must operate within a tenant context.")
    return principal.tenant_id


class ExportRequest(BaseModel):
    """Dataset export request."""

    limit: int = Field(default=200, ge=1, le=2000)
    include_policy_corpus: bool = True


class RunRegister(BaseModel):
    """Register a new fine-tune run for tracking."""

    name: str = Field(min_length=1, max_length=128)
    base_model: str = Field(min_length=1, max_length=128)
    provider: str = Field(min_length=1, max_length=32)
    dataset: str = Field(min_length=1, max_length=256)
    notes: str = Field(default="", max_length=1000)


class RunUpdate(BaseModel):
    """Update a tracked run."""

    status: str | None = None
    external_job_id: str | None = Field(default=None, max_length=128)
    notes: str | None = Field(default=None, max_length=1000)


@router.post("/datasets/export", dependencies=[Depends(finetuning_write)])
async def export_dataset(
    payload: ExportRequest, principal: PrincipalDep, db: DbDep
) -> dict[str, Any]:
    """Export conversations (+policy corpus) as a JSONL fine-tune dataset."""
    result = await DatasetExporter(db).export_conversations(
        tenant_id=_tenant(principal),
        limit=payload.limit,
        include_policy_corpus=payload.include_policy_corpus,
    )
    return {
        "path": result.path,
        "records": result.records,
        "skipped_incomplete": result.skipped_incomplete,
        "sources": result.sources,
        "created_at": result.created_at,
    }


@router.get("/datasets", dependencies=[Depends(finetuning_read)])
async def list_datasets(principal: PrincipalDep) -> dict[str, Any]:
    """Exported JSONL datasets (paths + sizes)."""
    _tenant(principal)
    from finetuning.dataset_export import EXPORT_DIR, REPO_ROOT

    files: list[dict[str, Any]] = []
    if EXPORT_DIR.exists():
        for path in sorted(EXPORT_DIR.glob("*.jsonl"), reverse=True):
            files.append(
                {
                    "path": str(path.relative_to(REPO_ROOT)),
                    "records": sum(
                        1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
                    ),
                    "size_bytes": path.stat().st_size,
                }
            )
    return {"datasets": files}


@router.get("/runs", dependencies=[Depends(finetuning_read)])
async def list_runs(principal: PrincipalDep) -> dict[str, Any]:
    """All tracked fine-tune runs."""
    _ = _tenant(principal)
    return {"runs": [vars(run) for run in RunRegistry().list_runs()]}


@router.post("/runs", dependencies=[Depends(finetuning_write)])
async def register_run(payload: RunRegister, principal: PrincipalDep) -> dict[str, Any]:
    """Track a new fine-tune run."""
    _ = _tenant(principal)
    run = RunRegistry().register(
        name=payload.name,
        base_model=payload.base_model,
        provider=payload.provider,
        dataset=payload.dataset,
        notes=payload.notes,
    )
    return vars(run)


@router.patch("/runs/{run_id}", dependencies=[Depends(finetuning_write)])
async def update_run(run_id: str, payload: RunUpdate, principal: PrincipalDep) -> dict[str, Any]:
    """Update run status / external job id / notes."""
    _ = _tenant(principal)
    try:
        run = RunRegistry().update(
            run_id,
            status=payload.status,
            external_job_id=payload.external_job_id,
            notes=payload.notes,
        )
    except RunNotFoundError as exc:
        raise NotFoundError("Run not found.") from exc
    return vars(run)


@router.delete("/runs/{run_id}", status_code=204, dependencies=[Depends(finetuning_write)])
async def delete_run(run_id: str, principal: PrincipalDep) -> Response:
    """Remove a run from tracking."""
    _ = _tenant(principal)
    try:
        RunRegistry().delete(run_id)
    except RunNotFoundError as exc:
        raise NotFoundError("Run not found.") from exc
    return Response(status_code=204)
