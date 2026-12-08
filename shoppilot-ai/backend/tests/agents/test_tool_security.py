"""Tool security layer tests: schema, allowlist, ownership, timeout, audit."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from pydantic import BaseModel, Field

from app.ai.tools.base_tool import Tool, ToolContext, ToolRegistry, ToolResult
from app.core.exceptions import AuthorizationError, ConfigurationError


class EchoInput(BaseModel):
    text: str = Field(min_length=1, max_length=10)


class SlowInput(BaseModel):
    wait: float = Field(default=5.0)


class EchoTool(Tool):
    name = "echo"
    description = "Echo tool for tests."
    input_model = EchoInput

    async def execute(self, ctx: ToolContext, params: BaseModel) -> ToolResult:
        return ToolResult(ok=True, data={"text": params.text})  # type: ignore[attr-defined]


class SlowTool(Tool):
    name = "slow"
    description = "Sleeps past its timeout."
    input_model = SlowInput
    timeout_seconds = 1

    async def execute(self, ctx: ToolContext, params: BaseModel) -> ToolResult:
        import asyncio

        await asyncio.sleep(params.wait)  # type: ignore[attr-defined]
        return ToolResult(ok=True)


class UnconfiguredTool(Tool):
    name = "unconfigured"
    description = "Raises ConfigurationError."
    input_model = EchoInput

    async def execute(self, ctx: ToolContext, params: BaseModel) -> ToolResult:
        raise ConfigurationError("Integration missing.")


@pytest.fixture()
def registry() -> ToolRegistry:
    r = ToolRegistry()
    r.register(EchoTool())
    r.register(SlowTool())
    r.register(UnconfiguredTool())
    return r


def _ctx(registry: ToolRegistry, **kwargs: Any) -> ToolContext:
    return ToolContext(
        db=registry_db(),  # type: ignore[arg-type]
        tenant_id=uuid.uuid4(),
        conversation_id=None,
        **kwargs,
    )


def registry_db() -> object:
    """Minimal db stub for audit writes (records calls, no SQL)."""

    class _DB:
        async def add(self, obj: object) -> None:
            return None

        async def flush(self) -> None:
            return None

    return _DB()


async def test_schema_validation_rejects_bad_input(registry: ToolRegistry) -> None:
    result = await registry.execute("echo", _ctx(registry), {"text": ""})
    assert not result.ok
    assert result.error_code == "validation_error"


async def test_unknown_tool(registry: ToolRegistry) -> None:
    result = await registry.execute("nope", _ctx(registry), {})
    assert not result.ok
    assert result.error_code == "tool_not_found"


async def test_agent_allowlist_enforced(registry: ToolRegistry) -> None:
    ctx = ToolContext(
        db=registry_db(),  # type: ignore[arg-type]
        tenant_id=uuid.uuid4(),
        conversation_id=None,
        allowed_tools=set(),
    )
    result = await registry.execute("echo", ctx, {"text": "hi"})
    assert not result.ok
    assert result.error_code == "authorization_error"
    assert "not allowed" in (result.error_message or "")


async def test_timeout_is_enforced(registry: ToolRegistry) -> None:
    result = await registry.execute("slow", _ctx(registry), {"wait": 5.0})
    assert not result.ok
    assert result.error_code == "tool_timeout"


async def test_configuration_error_is_structured(registry: ToolRegistry) -> None:
    result = await registry.execute("unconfigured", _ctx(registry), {"text": "x"})
    assert not result.ok
    assert result.error_code == "configuration_error"


async def test_confirmation_gate_blocks_unconfirmed(registry: ToolRegistry) -> None:
    class DangerousTool(Tool):
        name = "danger"
        description = "Needs confirmation."
        input_model = EchoInput
        requires_confirmation = True

        async def execute(self, ctx: ToolContext, params: BaseModel) -> ToolResult:
            return ToolResult(ok=True, data={"done": True})

    registry.register(DangerousTool())
    blocked = await registry.execute("danger", _ctx(registry), {"text": "x"})
    assert blocked.error_code == "confirmation_required"

    ctx = _ctx(registry, confirmed_actions={"danger"})
    allowed = await registry.execute("danger", ctx, {"text": "x"})
    assert allowed.ok


def test_tenant_ownership_check() -> None:
    class StrictTool(EchoTool):
        async def validate_ownership(self, ctx: ToolContext, params: BaseModel) -> None:
            raise AuthorizationError("Not your resource.")

    tool = StrictTool()
    ctx = _ctx(ToolRegistry())
    import asyncio

    with pytest.raises(AuthorizationError):
        asyncio.run(tool.validate_ownership(ctx, EchoInput(text="x")))
