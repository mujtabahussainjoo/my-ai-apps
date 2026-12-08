# ADR-0003: LangGraph for multi-agent orchestration

**Status:** Accepted · **Date:** 2026-12-05

## Context

The orchestrator needs conditional routing, sequential/parallel agent steps,
retry/timeout semantics, human-in-the-loop gates and checkpointing.

## Decision

Use LangGraph as the orchestration engine with a typed Pydantic state object
and graph nodes for intent classification, each specialist agent, guardrail
stages and escalation.

## Consequences

- Graph semantics map directly to the requirements (conditional edges,
  parallel fan-out, persistence).
- Agents remain plain services testable without the graph runtime.
- Coupling risk to a fast-moving library is mitigated by isolating graph
  construction inside `app/ai/orchestration/` — agents never import LangGraph.
