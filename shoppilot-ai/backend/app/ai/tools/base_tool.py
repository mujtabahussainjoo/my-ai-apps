"""Tool contract + security layer.

The LLM can *choose* a tool; it can never grant itself permission. Every
execution passes schema validation, agent allowlist, tenant-ownership
validation, timeout and audit logging.
"""

from __future__ import annotations

import abc
import asyncio
import uuid
from abc import abstractmethod
from dataclasses import dataclass, field
from typing import Any, ClassVar

import structlog
from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    AppError,
    AuthorizationError,
    ConfigurationError,
    ValidationFailedError,
)
from database.models import ToolExecution

logger = structlog.get_logger(__name__)


class ToolContext:
    """Runtime context passed to every tool execution."""

    def __init__(
        self,
        *,
        db: AsyncSession,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID | None,
        customer_id: str | None = None,
        allowed_tools: set[str] | None = None,
        confirmed_actions: set[str] | None = None,
    ) -> None:
        self.db = db
        self.tenant_id = tenant_id
        self.conversation_id = conversation_id
        self.customer_id = customer_id
        self.allowed_tools = allowed_tools  # agent allowlist (None = unrestricted by agent)
        self.confirmed_actions = confirmed_actions or set()


@dataclass
class ToolResult:
    """Structured tool outcome returned to the agent."""

    ok: bool
    data: dict[str, Any] = field(default_factory=dict)
    error_code: str | None = None
    error_message: str | None = None

    def to_state(self) -> dict[str, Any]:
        """Compact form stored in orchestration state / audit."""
        return {
            "ok": self.ok,
            "data": self.data,
            "error_code": self.error_code,
            "error_message": self.error_message,
        }


class Tool(abc.ABC):
    """Base class for all registered tools."""

    name: ClassVar[str]
    description: ClassVar[str]
    input_model: ClassVar[type[BaseModel]]
    requires_confirmation: ClassVar[bool] = False
    timeout_seconds: ClassVar[int] = 10
    idempotent: ClassVar[bool] = False

    @abstractmethod
    async def execute(self, ctx: ToolContext, params: BaseModel) -> ToolResult:
        """Run the tool with validated params."""

    async def validate_ownership(self, ctx: ToolContext, params: BaseModel) -> None:
        """Tenant/resource ownership check — default: tenant context required."""
        if ctx.tenant_id is None:
            raise AuthorizationError("No tenant context for tool execution.")


class ToolRegistry:
    """Registry + secured execution entrypoint."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        """Register a tool implementation."""
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        """Look up a tool by name."""
        return self._tools.get(name)

    def names(self) -> list[str]:
        """All registered tool names."""
        return sorted(self._tools)

    async def execute(self, name: str, ctx: ToolContext, params: dict[str, Any]) -> ToolResult:
        """Validate + authorize + run + audit a tool execution."""
        tool = self._tools.get(name)
        if tool is None:
            return ToolResult(
                ok=False, error_code="tool_not_found", error_message=f"Unknown tool: {name}"
            )

        started = asyncio.get_event_loop().time()
        status = "success"
        error: str | None = None
        result: ToolResult | None = None
        try:
            result = await self._run_checks(tool, ctx, params)
        except ValidationFailedError as exc:
            status, error = "failed", exc.message
            result = ToolResult(ok=False, error_code=exc.code, error_message=exc.message)
        except AuthorizationError as exc:
            status, error = "blocked", exc.message
            result = ToolResult(ok=False, error_code=exc.code, error_message=exc.message)
        except ConfigurationError as exc:
            status, error = "failed", exc.message
            result = ToolResult(ok=False, error_code=exc.code, error_message=exc.message)
        except TimeoutError:
            status, error = "failed", "Tool execution timed out."
            result = ToolResult(ok=False, error_code="tool_timeout", error_message=error)
        except AppError as exc:
            status, error = "failed", exc.message
            result = ToolResult(ok=False, error_code=exc.code, error_message=exc.message)
        except Exception as exc:  # noqa: BLE001 — audited, then surfaced structurally
            logger.exception("tool.unexpected_error", tool=name)
            status, error = "failed", str(exc)
            result = ToolResult(
                ok=False, error_code="tool_error", error_message="Tool execution failed."
            )
        finally:
            latency_ms = int((asyncio.get_event_loop().time() - started) * 1000)
            from app.core.metrics import TOOL_EXECUTIONS

            TOOL_EXECUTIONS.inc((name, status))
            await self._audit(ctx, name, params, result, status, error, latency_ms)
        assert result is not None
        return result

    async def _run_checks(self, tool: Tool, ctx: ToolContext, params: dict[str, Any]) -> ToolResult:
        """Schema validation → agent allowlist → confirmation gate → ownership → run."""
        try:
            validated = tool.input_model.model_validate(params)
        except ValidationError as exc:
            raise ValidationFailedError(
                "Tool input failed schema validation.",
                details={"errors": exc.errors(include_url=False)},
            ) from exc

        if ctx.allowed_tools is not None and tool.name not in ctx.allowed_tools:
            raise AuthorizationError(f"Tool '{tool.name}' is not allowed for this agent.")

        if tool.requires_confirmation and tool.name not in ctx.confirmed_actions:
            return ToolResult(
                ok=False,
                data={"requires_confirmation": True, "tool": tool.name, "params": params},
                error_code="confirmation_required",
                error_message="This action requires explicit customer confirmation.",
            )

        await tool.validate_ownership(ctx, validated)

        return await asyncio.wait_for(tool.execute(ctx, validated), timeout=tool.timeout_seconds)

    async def _audit(
        self,
        ctx: ToolContext,
        name: str,
        params: dict[str, Any],
        result: ToolResult | None,
        status: str,
        error: str | None,
        latency_ms: int,
    ) -> None:
        """Persist an audit row for every tool execution."""
        ctx.db.add(
            ToolExecution(
                tenant_id=ctx.tenant_id,
                conversation_id=ctx.conversation_id,
                tool_name=name,
                input_payload=params,
                output_payload=result.data if result else None,
                status=status,
                error_message=error,
                latency_ms=latency_ms,
                triggered_by="agent",
            )
        )
        await ctx.db.flush()
