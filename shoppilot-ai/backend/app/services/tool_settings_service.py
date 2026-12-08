"""Tool settings service — per-tenant tool enable/disable + metadata.

The registry defines what exists (code); this service records what each
tenant allows (DB). Effective registry = default tools minus disabled ones,
so admins can tune which Magento REST APIs the agents may call without code
changes.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import ToolConfig


class ToolSettingsService:
    """Read/override tool availability for a tenant."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def disabled_tools(self, tenant_id: uuid.UUID) -> set[str]:
        """Names of tools the tenant has disabled."""
        rows = await self.db.execute(
            select(ToolConfig).where(
                ToolConfig.tenant_id == tenant_id,
                ToolConfig.enabled.is_(False),
            )
        )
        return {row.tool_name for row in rows.scalars().all()}

    async def settings_map(self, tenant_id: uuid.UUID) -> dict[str, dict[str, Any]]:
        """tool_name → {enabled, settings} overrides for the tenant."""
        rows = await self.db.execute(select(ToolConfig).where(ToolConfig.tenant_id == tenant_id))
        return {
            row.tool_name: {"enabled": row.enabled, "settings": row.settings or {}}
            for row in rows.scalars().all()
        }

    async def set_tool(
        self,
        tenant_id: uuid.UUID,
        tool_name: str,
        *,
        enabled: bool | None = None,
        settings: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Upsert one tool's configuration."""
        row = (
            await self.db.execute(
                select(ToolConfig).where(
                    ToolConfig.tenant_id == tenant_id,
                    ToolConfig.tool_name == tool_name,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            row = ToolConfig(
                tenant_id=tenant_id,
                tool_name=tool_name,
                enabled=enabled if enabled is not None else True,
                settings=settings or {},
            )
            self.db.add(row)
        else:
            if enabled is not None:
                row.enabled = enabled
            if settings is not None:
                row.settings = settings
        await self.db.flush()
        return {"tool_name": row.tool_name, "enabled": row.enabled, "settings": row.settings or {}}
