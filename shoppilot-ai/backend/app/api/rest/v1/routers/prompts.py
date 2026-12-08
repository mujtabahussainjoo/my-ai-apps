"""Prompt management endpoints (templates + versions, minimal real CRUD)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.dependencies import DbDep, PrincipalDep, require_permission
from app.core.exceptions import AuthorizationError, NotFoundError
from app.core.rbac import PermissionCode
from database.models import PromptTemplate, PromptVersion

router = APIRouter(prefix="/prompts", tags=["Prompts"])

prompts_read = require_permission(PermissionCode.PROMPTS_READ)
prompts_write = require_permission(PermissionCode.PROMPTS_WRITE)


def _tenant(principal: PrincipalDep) -> uuid.UUID:
    """Resolve tenant scope."""
    if principal.tenant_id is None:
        raise AuthorizationError("Platform admins must operate within a tenant context.")
    return principal.tenant_id


class PromptVersionOut(BaseModel):
    """A prompt version."""

    id: uuid.UUID
    version: int
    body: str
    status: str
    is_active: bool
    created_at: datetime


class PromptTemplateOut(BaseModel):
    """A prompt template with its versions."""

    id: uuid.UUID
    key: str
    name: str
    description: str | None
    versions: list[PromptVersionOut]


class PromptTemplateIn(BaseModel):
    """Create a template with an initial draft version."""

    key: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9_-]+$")
    name: str = Field(min_length=1)
    description: str | None = None
    body: str = Field(min_length=1, max_length=50000)


class PromptVersionIn(BaseModel):
    """Add a new draft version."""

    body: str = Field(min_length=1, max_length=50000)


@router.get("", dependencies=[Depends(prompts_read)])
async def list_prompts(principal: PrincipalDep, db: DbDep) -> dict[str, object]:
    """List the tenant's prompt templates with versions."""
    tenant_id = _tenant(principal)
    rows = (
        (
            await db.execute(
                select(PromptTemplate)
                .where(
                    PromptTemplate.tenant_id == tenant_id,
                    PromptTemplate.deleted_at.is_(None),
                )
                .order_by(PromptTemplate.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    items = []
    for template in rows:
        versions = (
            (
                await db.execute(
                    select(PromptVersion)
                    .where(PromptVersion.template_id == template.id)
                    .order_by(PromptVersion.version.desc())
                )
            )
            .scalars()
            .all()
        )
        items.append(
            PromptTemplateOut(
                id=template.id,
                key=template.key,
                name=template.name,
                description=template.description,
                versions=[
                    PromptVersionOut(
                        id=v.id,
                        version=v.version,
                        body=v.body,
                        status=v.status,
                        is_active=v.is_active,
                        created_at=v.created_at,
                    )
                    for v in versions
                ],
            ).model_dump()
        )
    return {"items": items, "total": len(items)}


@router.post("", status_code=201, dependencies=[Depends(prompts_write)])
async def create_prompt(
    payload: PromptTemplateIn, principal: PrincipalDep, db: DbDep
) -> dict[str, object]:
    """Create a template with its first draft version."""
    tenant_id = _tenant(principal)
    existing = (
        await db.execute(
            select(PromptTemplate).where(
                PromptTemplate.tenant_id == tenant_id,
                PromptTemplate.key == payload.key,
                PromptTemplate.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        from app.core.exceptions import ConflictError

        raise ConflictError(f"Prompt key already exists: {payload.key}")
    template = PromptTemplate(
        tenant_id=tenant_id,
        key=payload.key,
        name=payload.name,
        description=payload.description,
    )
    db.add(template)
    await db.flush()
    version = PromptVersion(
        template_id=template.id,
        version=1,
        body=payload.body,
        status="draft",
        created_by=principal.user_id,
    )
    db.add(version)
    await db.flush()
    return {
        "id": str(template.id),
        "key": template.key,
        "name": template.name,
        "version": version.version,
        "status": version.status,
    }


@router.post("/{template_id}/versions", status_code=201, dependencies=[Depends(prompts_write)])
async def add_version(
    template_id: uuid.UUID, payload: PromptVersionIn, principal: PrincipalDep, db: DbDep
) -> dict[str, object]:
    """Add a draft version to a template."""
    tenant_id = _tenant(principal)
    template = await db.get(PromptTemplate, template_id)
    if template is None or template.tenant_id != tenant_id:
        raise NotFoundError("Prompt template not found.")
    latest = (
        (
            await db.execute(
                select(PromptVersion)
                .where(PromptVersion.template_id == template_id)
                .order_by(PromptVersion.version.desc())
            )
        )
        .scalars()
        .first()
    )
    version = PromptVersion(
        template_id=template_id,
        version=(latest.version + 1) if latest else 1,
        body=payload.body,
        status="draft",
        created_by=principal.user_id,
    )
    db.add(version)
    await db.flush()
    return {"id": str(version.id), "version": version.version, "status": version.status}


@router.post("/{template_id}/versions/{version_id}/publish", dependencies=[Depends(prompts_write)])
async def publish_version(
    template_id: uuid.UUID, version_id: uuid.UUID, principal: PrincipalDep, db: DbDep
) -> dict[str, object]:
    """Publish a version (deactivates others)."""
    tenant_id = _tenant(principal)
    template = await db.get(PromptTemplate, template_id)
    if template is None or template.tenant_id != tenant_id:
        raise NotFoundError("Prompt template not found.")
    version = await db.get(PromptVersion, version_id)
    if version is None or version.template_id != template_id:
        raise NotFoundError("Prompt version not found.")
    siblings = (
        (await db.execute(select(PromptVersion).where(PromptVersion.template_id == template_id)))
        .scalars()
        .all()
    )
    for sibling in siblings:
        sibling.is_active = False
        if sibling.status == "published":
            sibling.status = "archived"
    version.status = "published"
    version.is_active = True
    await db.flush()
    return {"id": str(version.id), "version": version.version, "status": version.status}


@router.delete("/{template_id}", status_code=204, dependencies=[Depends(prompts_write)])
async def delete_prompt(template_id: uuid.UUID, principal: PrincipalDep, db: DbDep) -> Response:
    """Soft-delete a prompt template."""
    from fastapi import Response

    tenant_id = _tenant(principal)
    template = await db.get(PromptTemplate, template_id)
    if template is None or template.tenant_id != tenant_id:
        raise NotFoundError("Prompt template not found.")
    template.deleted_at = datetime.now(UTC)
    await db.flush()
    return Response(status_code=204)
