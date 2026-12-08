"""Agent runtime dependencies + base agent."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, ClassVar

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.context.context_manager import ContextManager
from app.ai.orchestration.llm_client import LLMClient
from app.ai.tools.base_tool import ToolContext, ToolRegistry

logger = structlog.get_logger(__name__)

ResponseBuilder = Callable[[str], str]


@dataclass
class AgentDeps:
    """Everything an agent needs, injected (never imported globals)."""

    db: AsyncSession
    llm: LLMClient
    tools: ToolRegistry
    context: ContextManager
    tenant_id: uuid.UUID
    conversation_id: uuid.UUID
    customer_id: str | None = None
    customer_email: str | None = None
    contact_details: dict[str, str] | None = None
    confirmed_actions: set[str] = field(default_factory=set)
    extra_allowed_tools: set[str] = field(default_factory=set)

    def tool_context(self, allowed_tools: set[str] | None) -> ToolContext:
        """Build the tool execution context for this agent turn.

        Tenant-configured custom tools are callable from every agent (the
        admin opted in); agent allowlists keep governing built-in tools.
        """
        allowed = None if allowed_tools is None else (set(allowed_tools) | self.extra_allowed_tools)
        return ToolContext(
            db=self.db,
            tenant_id=self.tenant_id,
            conversation_id=self.conversation_id,
            customer_id=self.customer_id,
            allowed_tools=allowed,
            confirmed_actions=self.confirmed_actions,
        )


class BaseAgent:
    """Common behavior: system prompt, LLM call with graceful degradation."""

    key: ClassVar[str] = ""
    allowed_tools: ClassVar[set[str]] = set()
    default_response = ""

    def __init__(self) -> None:
        self._instructions: str | None = None

    async def instructions(self, deps: AgentDeps) -> str:
        """Resolve agent instructions (cached per instance)."""
        if self._instructions is None:
            from app.ai.agents.instructions import load_instructions

            self._instructions = await load_instructions(deps.db, self.key)
        return self._instructions

    async def respond(
        self,
        deps: AgentDeps,
        *,
        history: list[dict[str, str]],
        message: str,
        tool_context_notes: list[str] | None = None,
        max_tokens: int = 800,
    ) -> tuple[str, bool]:
        """Generate a response; returns (text, degraded).

        Degraded=True means no LLM was available — the deterministic fallback
        text is used instead of faking a fluent answer.
        """
        available = await deps.llm.available(deps.tenant_id, "conversation")
        if not available:
            return self.default_response, True
        system = await self.instructions(deps)
        if tool_context_notes:
            system += "\n\nContext notes:\n" + "\n".join(f"- {n}" for n in tool_context_notes)
        messages: list[dict[str, str] | Any] = [{"role": "system", "content": system}]
        messages.extend(history)
        messages.append({"role": "user", "content": message})
        response = await deps.llm.complete(
            messages, deps.tenant_id, "conversation", max_output_tokens=max_tokens
        )
        return response.content, False

    async def run_tool(self, deps: AgentDeps, tool_name: str, params: dict[str, Any]) -> Any:
        """Execute a tool through the security layer (audit + ownership)."""
        return await deps.tools.execute(tool_name, deps.tool_context(self.allowed_tools), params)
