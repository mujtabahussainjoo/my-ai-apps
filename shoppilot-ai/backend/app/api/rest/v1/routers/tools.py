"""Tool settings endpoints — admin visibility + control over AI tool calls."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from app.ai.tools.registry import describe_tools
from app.api.dependencies import DbDep, PrincipalDep, require_permission
from app.core.exceptions import AuthorizationError, NotFoundError
from app.core.rbac import PermissionCode
from app.services.custom_tool_service import CustomToolService
from app.services.tool_settings_service import ToolSettingsService

router = APIRouter(prefix="/tools", tags=["Tool Settings"])

tools_read = require_permission(PermissionCode.AGENTS_READ)
tools_write = require_permission(PermissionCode.AGENTS_WRITE)


def _tenant(principal: PrincipalDep) -> Any:
    if principal.tenant_id is None:
        raise AuthorizationError("Platform admins must operate within a tenant context.")
    return principal.tenant_id


class ToolSettingsUpdate(BaseModel):
    """Enable/disable a tool (and optional tool-specific settings)."""

    enabled: bool
    settings: dict[str, Any] = Field(default_factory=dict)


@router.get("/settings", dependencies=[Depends(tools_read)])
async def list_tool_settings(principal: PrincipalDep, db: DbDep) -> dict[str, Any]:
    """All registered tools with the tenant's effective enabled state."""
    tenant_id = _tenant(principal)
    overrides = await ToolSettingsService(db).settings_map(tenant_id)
    tools = []
    for meta in describe_tools():
        override = overrides.get(meta["name"], {})
        tools.append(
            {
                **meta,
                "enabled": override.get("enabled", True),
                "settings": override.get("settings", {}),
            }
        )
    return {"tools": tools}


@router.put("/settings/{tool_name}", dependencies=[Depends(tools_write)])
async def update_tool_settings(
    tool_name: str, payload: ToolSettingsUpdate, principal: PrincipalDep, db: DbDep
) -> dict[str, Any]:
    """Enable/disable + configure one tool for the tenant."""
    tenant_id = _tenant(principal)
    known = {meta["name"] for meta in describe_tools()}
    if tool_name not in known:
        raise NotFoundError(f"Unknown tool '{tool_name}'.")
    result = await ToolSettingsService(db).set_tool(
        tenant_id, tool_name, enabled=payload.enabled, settings=payload.settings
    )
    return result


# ---------------------------------------------------------------- custom tools
class CustomToolIn(BaseModel):
    """Create/update a custom platform tool (REST or GraphQL)."""

    name: str = Field(min_length=3, max_length=50)
    title: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=1000)
    platform: str = Field(default="custom", max_length=32)
    api_kind: str = Field(default="rest", max_length=16)
    http_method: str = Field(default="GET", max_length=8)
    endpoint: str = Field(min_length=1, max_length=512)
    graphql_query: str | None = Field(default=None, max_length=5000)
    params: list[dict[str, Any]] = Field(default_factory=list)
    auth_mode: str = Field(default="store_integration", max_length=24)
    token: str | None = Field(default=None, max_length=512)
    base_url: str | None = Field(default=None, max_length=512)
    requires_confirmation: bool = False
    timeout_seconds: int = Field(default=10, ge=1, le=60)
    enabled: bool = True


@router.get("/custom", dependencies=[Depends(tools_read)])
async def list_custom_tools(principal: PrincipalDep, db: DbDep) -> dict[str, Any]:
    """Tenant-defined custom tools (any platform, REST + GraphQL)."""
    tenant_id = _tenant(principal)
    rows = await CustomToolService(db).list_tools(tenant_id)
    return {
        "tools": [
            {
                "id": str(row.id),
                "name": row.name,
                "title": row.title,
                "description": row.description,
                "platform": row.platform,
                "api_kind": row.api_kind,
                "http_method": row.http_method,
                "endpoint": row.endpoint,
                "graphql_query": row.graphql_query,
                "params": row.params,
                "auth_mode": row.auth_mode,
                "requires_confirmation": row.requires_confirmation,
                "timeout_seconds": row.timeout_seconds,
                "enabled": row.enabled,
                "has_token": bool(row.token_encrypted),
            }
            for row in rows
        ]
    }


@router.post("/custom", dependencies=[Depends(tools_write)])
async def create_custom_tool(
    payload: CustomToolIn, principal: PrincipalDep, db: DbDep
) -> dict[str, Any]:
    """Register a new custom tool (live for the agents immediately)."""
    tenant_id = _tenant(principal)
    row = await CustomToolService(db).create_tool(tenant_id, payload.model_dump())
    return {"id": str(row.id), "name": row.name, "enabled": row.enabled}


@router.patch("/custom/{tool_id}", dependencies=[Depends(tools_write)])
async def update_custom_tool(
    tool_id: uuid.UUID, payload: CustomToolIn, principal: PrincipalDep, db: DbDep
) -> dict[str, Any]:
    """Update a custom tool (all fields optional except identity validation)."""
    tenant_id = _tenant(principal)
    row = await CustomToolService(db).update_tool(tenant_id, tool_id, payload.model_dump())
    return {"id": str(row.id), "name": row.name, "enabled": row.enabled}


@router.delete("/custom/{tool_id}", status_code=204, dependencies=[Depends(tools_write)])
async def delete_custom_tool(tool_id: uuid.UUID, principal: PrincipalDep, db: DbDep) -> Response:
    """Remove a custom tool (soft delete; registry drops it next build)."""
    tenant_id = _tenant(principal)
    await CustomToolService(db).delete_tool(tenant_id, tool_id)
    return Response(status_code=204)
