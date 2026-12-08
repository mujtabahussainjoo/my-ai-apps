"""Support ticketing tools (real implementation — writes to the database)."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.ai.tools.base_tool import Tool, ToolContext, ToolResult
from database.models import SupportTicket


class CreateTicketInput(BaseModel):
    """Input schema for ``ticket_create``."""

    title: str = Field(min_length=3, max_length=255)
    description: str | None = Field(default=None, max_length=4000)
    severity: str = Field(default="normal", pattern="^(low|normal|high|critical)$")
    team: str | None = Field(default=None, max_length=64)


class CreateTicketTool(Tool):
    """Creates a human-escalation support ticket."""

    name = "ticket_create"
    description = "Create a support ticket for human agents."
    input_model = CreateTicketInput
    requires_confirmation = False
    idempotent = False

    async def execute(self, ctx: ToolContext, params: BaseModel) -> ToolResult:
        """Insert the ticket and return its id."""
        ticket = SupportTicket(
            tenant_id=ctx.tenant_id,
            conversation_id=ctx.conversation_id,
            title=params.title,  # type: ignore[attr-defined]
            description=getattr(params, "description", None),
            severity=getattr(params, "severity", "normal"),
            team=getattr(params, "team", None),
            created_by_agent=True,
        )
        ctx.db.add(ticket)
        await ctx.db.flush()
        return ToolResult(
            ok=True,
            data={
                "ticket_id": str(ticket.id),
                "title": ticket.title,
                "severity": ticket.severity,
            },
        )


class SummarizeConversationInput(BaseModel):
    """Input schema for ``conversation_summarize``."""

    messages: list[str] = Field(min_length=1, max_length=100)
    max_chars: int = Field(default=600, ge=50, le=4000)


class SummarizeConversationTool(Tool):
    """Deterministic extractive summary of the conversation (LLM upgrade later)."""

    name = "conversation_summarize"
    description = "Summarize the conversation history for a human handoff."
    input_model = SummarizeConversationInput
    idempotent = True

    async def execute(self, ctx: ToolContext, params: BaseModel) -> ToolResult:
        """Extractive summary: first + last messages with issue anchoring."""
        messages = params.messages  # type: ignore[attr-defined]
        parts: list[str] = []
        if messages:
            parts.append(messages[0][:200])
        if len(messages) > 2:
            parts.append(f"… ({len(messages) - 2} more messages) …")
        parts.append(messages[-1][:200])
        summary = " ".join(parts)[: params.max_chars]  # type: ignore[attr-defined]
        return ToolResult(ok=True, data={"summary": summary, "message_count": len(messages)})
