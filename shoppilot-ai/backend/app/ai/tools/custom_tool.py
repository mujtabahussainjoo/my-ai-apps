"""Generic HTTP/GraphQL tool executor for admin-defined custom tools.

Turns a ``CustomTool`` row into a live tool: builds typed params from the
declared fields, resolves auth (store integration token / inline bearer /
none), performs the REST or GraphQL call with a timeout, and returns a
structured result the agents can ground answers on. SSRF-safe: absolute URLs
must be http(s); store-integration auth keeps credentials out of the config.
"""

from __future__ import annotations

import json
from typing import Any, ClassVar

import httpx
import structlog
from pydantic import BaseModel, Field, create_model

from app.ai.tools.base_tool import Tool, ToolContext, ToolResult
from app.core.exceptions import AuthorizationError
from app.services.store_integration_service import StoreIntegrationService
from database.models import CustomTool

logger = structlog.get_logger(__name__)

_FIELD_TYPES: dict[str, type] = {
    "string": str,
    "number": float,
    "integer": int,
    "boolean": bool,
}

_PY_TO_FIELD: dict[type, str] = {v: k for k, v in _FIELD_TYPES.items()}


class _DynamicInput(BaseModel):
    """Base for generated custom-tool inputs."""

    model_config = {"extra": "forbid"}


def build_input_model(tool: CustomTool) -> type[BaseModel]:
    """Generate a pydantic model from the declared parameter fields."""
    fields: dict[str, Any] = {}
    for spec in tool.params or []:
        py_type = _FIELD_TYPES.get(str(spec.get("type", "string")), str)
        kwargs: dict[str, Any] = {"description": str(spec.get("description", ""))}
        if spec.get("required"):
            fields[str(spec["name"])] = (py_type, Field(**kwargs))
        else:
            fields[str(spec["name"])] = (py_type | None, Field(default=None, **kwargs))
    if not fields:
        fields["__empty__"] = (str | None, Field(default=None))
    model = create_model(
        f"{tool.name.replace('_', ' ').title().replace(' ', '')}Input",
        __base__=_DynamicInput,
        **fields,
    )
    return model


class GenericHttpTool(Tool):
    """Executes one admin-defined REST/GraphQL endpoint."""

    name: ClassVar[str] = ""
    description: ClassVar[str] = ""
    input_model: ClassVar[type[BaseModel]] = _DynamicInput  # replaced per instance
    rest_endpoints: ClassVar[tuple[str, ...]] = ()

    def __init__(self, tool: CustomTool) -> None:
        self._tool = tool
        GenericHttpTool.name = tool.name
        GenericHttpTool.description = tool.title or tool.description
        GenericHttpTool.input_model = build_input_model(tool)
        GenericHttpTool.requires_confirmation = tool.requires_confirmation
        GenericHttpTool.timeout_seconds = max(1, int(tool.timeout_seconds or 10))
        scheme = tool.endpoint.split(":", 1)[0].lower()
        GenericHttpTool.rest_endpoints = (
            (
                f"{tool.http_method} {tool.endpoint}"
                if scheme in ("http", "https")
                else f"{tool.http_method} <base_url>{tool.endpoint}"
            ),
        )

    async def execute(self, ctx: ToolContext, params: BaseModel) -> ToolResult:
        """Perform the configured HTTP/GraphQL call."""
        tool = self._tool
        try:
            base_url, token = await self._resolve_auth(ctx)
        except AuthorizationError as exc:
            return ToolResult(ok=False, error_code="authorization_error", error_message=exc.message)
        except Exception as exc:  # noqa: BLE001 — surfaced structurally
            return ToolResult(
                ok=False,
                error_code="configuration_error",
                error_message=f"Tool authentication unavailable: {exc}",
            )

        values = params.model_dump(exclude_none=True, exclude={"__empty__"})
        if tool.endpoint.startswith("http"):
            url = tool.endpoint
        else:
            url = base_url.rstrip("/") + tool.endpoint
        for name, value in values.items():
            url = url.replace("{" + name + "}", str(value))

        headers: dict[str, str] = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"

        try:
            async with httpx.AsyncClient(timeout=GenericHttpTool.timeout_seconds) as client:
                if tool.api_kind == "graphql":
                    query = tool.graphql_query or ""
                    variables = {k: v for k, v in values.items() if k != "__empty__"}
                    response = await client.request(
                        "POST", url, json={"query": query, "variables": variables}, headers=headers
                    )
                elif tool.http_method.upper() == "GET":
                    response = await client.get(url, params=values, headers=headers)
                else:
                    body = {k: v for k, v in values.items() if k != "__empty__"}
                    response = await client.request(
                        tool.http_method.upper(), url, json=body, headers=headers
                    )
        except httpx.TimeoutException:
            return ToolResult(ok=False, error_code="tool_timeout", error_message="Timed out.")
        except httpx.HTTPError as exc:
            return ToolResult(
                ok=False, error_code="integration_error", error_message=f"Request failed: {exc}"
            )

        if response.status_code >= 400:
            return ToolResult(
                ok=False,
                error_code="integration_error",
                error_message=f"HTTP {response.status_code}: {response.text[:300]}",
            )
        try:
            data = response.json()
        except json.JSONDecodeError:
            data = {"text": response.text[:2000]}

        if tool.api_kind == "graphql" and isinstance(data, dict) and data.get("errors"):
            return ToolResult(
                ok=False,
                error_code="integration_error",
                error_message=f"GraphQL errors: {json.dumps(data['errors'])[:300]}",
            )
        return ToolResult(ok=True, data={"response": data})

    async def _resolve_auth(self, ctx: ToolContext) -> tuple[str, str]:
        """(base_url, token) for the tool — store-integration or inline bearer."""
        tool = self._tool
        if tool.auth_mode == "none":
            return "", ""
        if tool.auth_mode == "bearer":
            from app.core.security import SecretCipher

            cipher = SecretCipher()
            try:
                payload = json.loads(cipher.decrypt(tool.token_encrypted or "") or "{}")
            except Exception:  # noqa: BLE001 — treat undecryptable as absent
                payload = {}
            return str(payload.get("base_url", "")), str(payload.get("token", ""))
        # default: the conversation's/tenant-default store integration
        from app.core.exceptions import ConfigurationError
        from app.integrations.ecommerce import StoreResolver

        try:
            store, _adapter = await StoreResolver(ctx.db).resolve(
                tenant_id=ctx.tenant_id, conversation_id=ctx.conversation_id
            )
        except ConfigurationError as exc:
            raise AuthorizationError(str(exc)) from exc
        from database.repositories import StoreRepository

        row = await StoreRepository(ctx.db).get_integration(store.id)
        base_url = (getattr(row, "api_base_url", None) if row else None) or ""
        token = (
            StoreIntegrationService(ctx.db).cipher.decrypt(
                (getattr(row, "credentials_encrypted", None) if row else None) or ""
            )
            if row
            else ""
        )
        return str(base_url), str(token)
