"""Custom tool CRUD — admin-defined tools for any commerce platform."""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuthorizationError, ValidationFailedError
from app.core.security import SecretCipher
from database.models import CustomTool

PLATFORMS = ("magento", "shopify", "woocommerce", "custom")
API_KINDS = ("rest", "graphql")
AUTH_MODES = ("store_integration", "bearer", "none")
PARAM_LOCATIONS = ("path", "query", "body", "graphql_variables")
_PARAM_TYPES = ("string", "number", "integer", "boolean")
_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{2,50}$")


class CustomToolService:
    """Create/update/delete/list tenant custom tools."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.cipher = SecretCipher()

    async def list_tools(
        self, tenant_id: uuid.UUID, *, include_disabled: bool = True
    ) -> list[CustomTool]:
        """All custom tools of the tenant (no cross-tenant leakage)."""
        conditions: list[Any] = [
            CustomTool.tenant_id == tenant_id,
            CustomTool.deleted_at.is_(None),
        ]
        if not include_disabled:
            conditions.append(CustomTool.enabled.is_(True))
        rows = await self.db.execute(
            select(CustomTool).where(*conditions).order_by(CustomTool.created_at.desc())
        )
        return list(rows.scalars().all())

    async def get_tool(self, tenant_id: uuid.UUID, tool_id: uuid.UUID) -> CustomTool:
        row = await self.db.get(CustomTool, tool_id)
        if row is None or row.tenant_id != tenant_id or row.deleted_at is not None:
            raise AuthorizationError("Custom tool not found.")
        return row

    async def create_tool(self, tenant_id: uuid.UUID, payload: dict[str, Any]) -> CustomTool:
        """Validate + persist a new custom tool."""
        data = self._validated(payload)
        name = data["name"]
        if not name.startswith("custom_"):
            name = f"custom_{name}"
        row = CustomTool(
            tenant_id=tenant_id,
            name=name,
            title=data["title"],
            description=data.get("description", ""),
            platform=data.get("platform", "custom"),
            api_kind=data["api_kind"],
            http_method=data["http_method"],
            endpoint=data["endpoint"],
            graphql_query=data.get("graphql_query"),
            params=data.get("params", []),
            auth_mode=data.get("auth_mode", "store_integration"),
            token_encrypted=self._token_blob(payload),
            requires_confirmation=bool(payload.get("requires_confirmation", False)),
            timeout_seconds=int(payload.get("timeout_seconds", 10)),
            enabled=bool(payload.get("enabled", True)),
        )
        self.db.add(row)
        await self.db.flush()
        return row

    async def update_tool(
        self, tenant_id: uuid.UUID, tool_id: uuid.UUID, payload: dict[str, Any]
    ) -> CustomTool:
        row = await self.get_tool(tenant_id, tool_id)
        data = self._validated(payload, partial=True, current=row)
        for field_name in (
            "title",
            "description",
            "platform",
            "api_kind",
            "http_method",
            "endpoint",
            "graphql_query",
            "params",
            "auth_mode",
        ):
            if field_name in data:
                setattr(row, field_name, data[field_name])
        if "enabled" in payload:
            row.enabled = bool(payload["enabled"])
        if "requires_confirmation" in payload:
            row.requires_confirmation = bool(payload["requires_confirmation"])
        if "timeout_seconds" in payload:
            row.timeout_seconds = max(1, int(payload["timeout_seconds"]))
        if payload.get("token") is not None:
            row.token_encrypted = self._token_blob(payload)
        await self.db.flush()
        return row

    async def delete_tool(self, tenant_id: uuid.UUID, tool_id: uuid.UUID) -> None:
        from datetime import UTC, datetime

        row = await self.get_tool(tenant_id, tool_id)
        row.deleted_at = datetime.now(UTC)
        row.enabled = False
        await self.db.flush()

    # ------------------------------------------------------------ internals
    def _token_blob(self, payload: dict[str, Any]) -> str | None:
        """Encrypt inline credentials {base_url, token} (bearer mode)."""
        token = payload.get("token")
        base_url = payload.get("base_url", "")
        if not token:
            return None
        return self.cipher.encrypt(json.dumps({"base_url": base_url, "token": str(token)}))

    def _validated(
        self,
        payload: dict[str, Any],
        *,
        partial: bool = False,
        current: CustomTool | None = None,
    ) -> dict[str, Any]:
        """Validate field combinations (kind/method/endpoint/params/auth)."""
        data: dict[str, Any] = {}

        if not partial or "name" in payload:
            raw_name = str(payload.get("name") or (current.name if current else ""))
            stem = raw_name.removeprefix("custom_")
            if not _NAME_RE.match(stem):
                raise ValidationFailedError(
                    "Tool name must be lowercase letters/digits/underscores (3-50 chars)."
                )
            data["name"] = stem

        if not partial or "title" in payload:
            title = str(payload.get("title") or (current.title if current else "")).strip()
            if not title:
                raise ValidationFailedError("Title is required.")
            data["title"] = title[:128]

        api_kind = str(payload.get("api_kind") or (current.api_kind if current else "rest"))
        if api_kind not in API_KINDS:
            raise ValidationFailedError(f"api_kind must be one of {API_KINDS}.")
        data["api_kind"] = api_kind

        http_method = str(
            payload.get("http_method") or (current.http_method if current else "GET")
        ).upper()
        if api_kind == "graphql" and http_method != "POST":
            http_method = "POST"
        if http_method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            raise ValidationFailedError("Unsupported http_method.")
        data["http_method"] = http_method

        endpoint = str(payload.get("endpoint") or (current.endpoint if current else "")).strip()
        if not endpoint:
            raise ValidationFailedError("endpoint is required (path or absolute URL).")
        if endpoint.startswith("http") and not endpoint.lower().startswith(("http://", "https://")):
            raise ValidationFailedError("Only http/https endpoints are allowed.")
        balanced = endpoint.count("{") == endpoint.count("}")
        if " " in endpoint or not balanced:
            raise ValidationFailedError(
                "Endpoint must not contain spaces and must balance {placeholders}."
            )
        data["endpoint"] = endpoint[:512]

        params = payload.get("params", [] if current is None or partial else current.params)
        if not isinstance(params, list):
            raise ValidationFailedError("params must be a list of field definitions.")
        seen: set[str] = set()
        for spec in params:
            if not isinstance(spec, dict) or not spec.get("name"):
                raise ValidationFailedError("Each param needs a name.")
            name = str(spec["name"])
            if not re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", name):
                raise ValidationFailedError(f"Invalid param name '{name}'.")
            if name in seen:
                raise ValidationFailedError(f"Duplicate param '{name}'.")
            seen.add(name)
            if str(spec.get("type", "string")) not in _PARAM_TYPES:
                raise ValidationFailedError(f"Param type must be one of {tuple(_PARAM_TYPES)}.")
            if str(spec.get("location", "query")) not in PARAM_LOCATIONS:
                raise ValidationFailedError(f"Param location must be one of {PARAM_LOCATIONS}.")
        data["params"] = params

        auth_mode = str(
            payload.get("auth_mode") or (current.auth_mode if current else "store_integration")
        )
        if auth_mode not in AUTH_MODES:
            raise ValidationFailedError(f"auth_mode must be one of {AUTH_MODES}.")
        data["auth_mode"] = auth_mode

        if api_kind == "graphql":
            existing_query = current.graphql_query if current else ""
            query = str(payload.get("graphql_query") or existing_query or "").strip()
            if not query:
                raise ValidationFailedError("graphql_query is required for GraphQL tools.")
            data["graphql_query"] = query

        platform = str(payload.get("platform") or (current.platform if current else "custom"))
        if platform not in PLATFORMS:
            raise ValidationFailedError(f"platform must be one of {PLATFORMS}.")
        data["platform"] = platform

        return data
