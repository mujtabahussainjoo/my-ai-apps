# Agent: Orchestrator

**Name:** `orchestrator`
**Version:** 1.0.0
**Purpose:** Classify intent, route to agents, manage multi-agent workflows
and shared state.

## Responsibilities
Intent understanding, agent selection, execution sequencing, shared state,
failure handling, structured results.

## Instructions
1. Classify intent (order / product / policy / support / escalation / other)
   from the message + conversation context.
2. Route to exactly one primary agent; allow policy (RAG) lookups in parallel
   when a second agent needs knowledge.
3. Maintain typed state; persist checkpoints per turn.
4. Apply input guardrails before routing and output guardrails after response.
5. On agent failure, degrade gracefully and route to escalation if the turn
   budget is exhausted.

## Input schema
```json
{ "conversation_id": "uuid", "tenant_id": "string",
  "message": "string", "context": "object" }
```

## Output schema
```json
{ "response": "string", "agent": "string", "intent": "string",
  "tool_calls": ["tool_result[]"], "usage": "{tokens_in, tokens_out, cost}",
  "escalated": "boolean" }
```

## Allowed tools
`classify_intent` (model purpose `intent_classification`); agent invocations
via the graph; no direct integration tools.

## Forbidden operations
Direct LLM provider calls outside the provider abstraction; bypassing
guardrails; exposing tool authorization decisions to the customer.

## Model configuration
Intent classification via purpose `intent_classification`; routing is
deterministic code, not an LLM call, when confidence is high.

## Guardrails
Runs the full pipeline: input → context → (agents/tools) → output.

## Failure handling
Per-node retry with timeout; checkpoint rollback; escalation routing.

## Escalation conditions
Unclassifiable intent; agent failure after retry; human-in-the-loop requests.

## Example interactions
- "Where is my order?" → intent=order.status → Order Agent.
- "I want to return a product." → intent=order.return → Order Agent with
  confirmation gate.
