"""Agent configuration endpoints (list + update; versions publish)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.ai.agents.base_agent import BaseAgent
from app.ai.agents.instructions import AGENT_KEYS
from app.ai.agents.instructions import load_instructions as load_instructions_fn
from app.api.dependencies import DbDep, PrincipalDep, require_permission
from app.core.exceptions import AuthorizationError, NotFoundError
from app.core.rbac import PermissionCode
from database.models import AgentConfig

router = APIRouter(prefix="/agents", tags=["Agents"])

agents_read = require_permission(PermissionCode.AGENTS_READ)
agents_write = require_permission(PermissionCode.AGENTS_WRITE)


class AgentOut(BaseModel):
    """Agent configuration representation."""

    key: str
    instructions: str
    is_enabled: bool
    source: str  # database | file | builtin
    allowed_tools: list[str]


class AgentUpdate(BaseModel):
    """Agent update payload."""

    instructions: str | None = Field(default=None, max_length=20000)
    is_enabled: bool | None = None


async def _agent_configs(db: DbDep, tenant_id: uuid.UUID | None) -> dict[str, AgentConfig]:
    """DB overrides keyed by agent key."""
    rows = (
        (
            await db.execute(
                select(AgentConfig).where(
                    AgentConfig.tenant_id == tenant_id, AgentConfig.deleted_at.is_(None)
                )
            )
        )
        .scalars()
        .all()
    )
    return {row.key: row for row in rows}


@router.get("", response_model=list[AgentOut], dependencies=[Depends(agents_read)])
async def list_agents(principal: PrincipalDep, db: DbDep) -> list[AgentOut]:
    """List all runtime agents with effective instructions."""
    if principal.tenant_id is None:
        raise AuthorizationError("Platform admins must operate within a tenant context.")
    overrides = await _agent_configs(db, principal.tenant_id)
    items: list[AgentOut] = []
    for key in AGENT_KEYS:
        override = overrides.get(key)
        if override is not None and override.instructions:
            instructions, source = override.instructions, "database"
        else:
            instructions, source = await load_instructions_fn(db, key), "file"
        default_tools: set[str] = set()
        for agent_cls in _agent_classes():
            if agent_cls.key == key:
                default_tools = set(agent_cls.allowed_tools)
        items.append(
            AgentOut(
                key=key,
                instructions=instructions,
                is_enabled=override.is_enabled if override is not None else True,
                source=source,
                allowed_tools=sorted(default_tools),
            )
        )
    return items


@router.patch("/{key}", response_model=AgentOut, dependencies=[Depends(agents_write)])
async def update_agent(
    key: str, payload: AgentUpdate, principal: PrincipalDep, db: DbDep
) -> AgentOut:
    """Update an agent's instructions / enabled state (creates a DB override)."""
    if key not in AGENT_KEYS:
        raise NotFoundError(f"Unknown agent: {key}")
    if principal.tenant_id is None:
        raise AuthorizationError("Platform admins must operate within a tenant context.")
    overrides = await _agent_configs(db, principal.tenant_id)
    row = overrides.get(key)
    if row is None:
        row = AgentConfig(
            tenant_id=principal.tenant_id,
            key=key,
            name=key.replace("_", " ").title(),
            instructions=payload.instructions,
            is_enabled=payload.is_enabled if payload.is_enabled is not None else True,
            allowed_tools=[],
            execution_limits={},
        )
        db.add(row)
    else:
        if payload.instructions is not None:
            row.instructions = payload.instructions
        if payload.is_enabled is not None:
            row.is_enabled = payload.is_enabled
    await db.flush()
    instructions = row.instructions or await load_instructions_fn(db, key)
    return AgentOut(
        key=key,
        instructions=instructions,
        is_enabled=row.is_enabled,
        source="database" if row.instructions else "file",
        allowed_tools=[],
    )


def _agent_classes() -> list[type[BaseAgent]]:
    """All specialist agent classes (for allowed-tool defaults)."""
    from app.ai.agents import (
        EscalationAgent,
        OrderAgent,
        PolicyAgent,
        ProductAgent,
        SupportAgent,
    )

    return [
        type(OrderAgent()),
        type(ProductAgent()),
        type(PolicyAgent()),
        type(SupportAgent()),
        type(EscalationAgent()),
    ]
