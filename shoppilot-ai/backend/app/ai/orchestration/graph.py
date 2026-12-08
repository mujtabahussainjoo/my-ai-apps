"""LangGraph orchestration graph.

Nodes: classify intent → conditional route → specialist agent → END.
Agent dependencies are bound per invocation (never stored in state).
"""

from __future__ import annotations

import time
from collections.abc import Hashable
from typing import Any, cast

import structlog
from langgraph.graph import END, StateGraph

from app.ai.agents import (
    EscalationAgent,
    OrderAgent,
    PolicyAgent,
    ProductAgent,
    SupportAgent,
)
from app.ai.agents.base_agent import AgentDeps
from app.ai.orchestration.intent import IntentClassifier
from app.ai.orchestration.state import AgentState

logger = structlog.get_logger(__name__)

AGENTS: dict[str, Any] = {
    "order": OrderAgent(),
    "product": ProductAgent(),
    "policy": PolicyAgent(),
    "support": SupportAgent(),
    "escalation": EscalationAgent(),
}

ROUTE_MAP: dict[str, str] = {
    "order": "agent",
    "product": "agent",
    "policy": "agent",
    "support": "agent",
    "escalation": "agent",
    "other": "agent",
}


async def classify_node(state: AgentState) -> dict[str, Any]:
    """Classify the customer message."""
    # Detail-submission turns (structured form or volunteered prose) carry a
    # preset intent so the original request resumes without re-classification.
    override = state.get("intent_override")
    if override and override in AGENTS:
        return {
            "intent": override,
            "intent_confidence": 1.0,
            "intent_method": "override",
            "latency_ms": state.get("latency_ms", 0),
        }
    started = time.perf_counter()
    result = await IntentClassifier().classify(state.get("message", ""), state.get("history"))
    latency_ms = int((time.perf_counter() - started) * 1000)
    return {
        "intent": result.intent,
        "intent_confidence": result.confidence,
        "intent_method": result.method,
        "latency_ms": state.get("latency_ms", 0) + latency_ms,
    }


def build_graph(deps: AgentDeps) -> Any:
    """Assemble the orchestration graph with agent deps bound."""

    async def agent_node(state: AgentState) -> dict[str, Any]:
        """Run the selected specialist agent with the bound deps."""
        intent = state.get("intent", "other")
        agent = AGENTS.get(intent) or AGENTS["support"]
        output: dict[str, Any] = await agent.run(deps, dict(state))
        return output

    graph = StateGraph(AgentState)
    graph.add_node("classify", classify_node)
    graph.add_node("agent", agent_node)
    graph.set_entry_point("classify")
    graph.add_conditional_edges(
        "classify", route_after_classify, cast("dict[Hashable, str]", dict(ROUTE_MAP))
    )
    graph.add_edge("agent", END)
    return graph.compile()


def route_after_classify(state: AgentState) -> str:
    """Conditional edge: unknown/low-confidence intents go to support."""
    intent = state.get("intent", "other")
    if intent in AGENTS:
        return intent
    return "support"


async def run_graph(state: AgentState, deps: AgentDeps) -> AgentState:
    """Execute one orchestration turn."""
    graph = build_graph(deps)
    result: AgentState = await graph.ainvoke(state)
    return result
