"""Typed orchestration state shared by every graph node."""

from __future__ import annotations

import uuid
from typing import Any, TypedDict


class AgentState(TypedDict, total=False):
    """LangGraph state — typed, explicit, persisted per turn by ChatService.

    ``total=False`` because nodes write partial updates; LangGraph merges
    them into a single state object for the turn.
    """

    # Identity
    conversation_id: str
    tenant_id: str
    session_id: str
    customer_id: str | None
    contact_details: dict[str, str]  # name/email volunteered by the customer

    # The turn
    message: str
    history: list[dict[str, str]]  # {"role": "...", "content": "..."}

    # Orchestration outputs
    intent: str
    intent_confidence: float
    intent_method: str  # llm | rules | override
    agent_key: str

    # Detail collection (structured "provide name / email" flow, guests only)
    required_details: list[dict[str, str]]

    # Quick-reply chips for the client (contextual follow-up actions)
    suggestions: list[dict[str, str | None]]

    # Tool execution results (audit-safe payloads)
    tool_results: list[dict[str, Any]]
    pending_confirmation: dict[str, Any] | None

    # Preset intent (skips LLM classification — e.g. details-submission turns)
    intent_override: str | None

    # Guardrails + attribution
    guardrail_flags: list[str]
    assistant_message_id: str | None

    # Response
    response: str
    citations: list[dict[str, Any]]
    escalated: bool
    degraded_reason: str | None

    # Accounting
    tokens_in: int
    tokens_out: int
    latency_ms: int
    model_config_id: str | None


def empty_state(
    *,
    tenant_id: uuid.UUID,
    conversation_id: uuid.UUID,
    session_id: str,
    message: str,
    history: list[dict[str, str]],
    customer_id: str | None = None,
    contact_details: dict[str, str] | None = None,
    intent_override: str | None = None,
) -> AgentState:
    """Build a fresh state for one chat turn."""
    state = AgentState(
        conversation_id=str(conversation_id),
        tenant_id=str(tenant_id),
        session_id=session_id,
        customer_id=customer_id,
        contact_details=contact_details or {},
        message=message,
        history=history,
        tool_results=[],
        required_details=[],
        suggestions=[],
    )
    if intent_override:
        state["intent_override"] = intent_override
    return state
