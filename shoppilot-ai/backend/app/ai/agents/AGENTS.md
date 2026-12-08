# AGENTS.md — backend/app/ai/agents/

Specialist agents: order, product, policy (RAG), support, escalation.

## Rules

- Extend `base_agent.py`; keep one responsibility per agent — never a thin
  wrapper around one LLM call.
- Agents receive provider clients, tools, context and guardrails by injection
  (no direct imports of those modules' internals).
- Declare `allowed_tools`, guardrail requirements and escalation conditions
  in the agent definition (`config/agents/*.md` + DB config), never inline.
- Output must be structured (typed state), not free-form strings.
- Sensitive actions (cancel/refund) require customer-ownership validation and
  a confirmation gate handled through the tool security layer.
- Test every decision branch: routing, tool selection, failure, escalation.
