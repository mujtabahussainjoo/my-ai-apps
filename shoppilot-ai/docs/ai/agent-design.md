# Agent Design

Runtime agent definitions are Markdown files in `config/agents/`
(`order_agent.md`, `product_agent.md`, `policy_agent.md`, `support_agent.md`,
`escalation_agent.md`, `orchestrator.md`) — versioned, configurable from the
admin dashboard, and mirrored by typed implementations in
`backend/app/ai/agents/`.

Each definition includes: name, purpose, responsibilities, instructions,
input/output schemas, allowed tools, forbidden operations, model
configuration reference, guardrail requirements, failure handling, escalation
conditions and example interactions. See
[../architecture/agentic-ai-architecture.md](../architecture/agentic-ai-architecture.md)
for the execution model.
