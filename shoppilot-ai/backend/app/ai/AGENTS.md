# AGENTS.md — backend/app/ai/

The AI engine: providers, orchestration, agents, RAG, context, guardrails,
tools.

## Layout

- `providers/` — LLM provider abstraction (`base.py` is the contract) and
  adapters (openai, anthropic, gemini, ollama, generic OpenAI-compatible) +
  `registry.py`
- `orchestration/` — LangGraph graph, typed state, router, workflows
- `agents/` — specialist agents (order, product, policy, support, escalation)
  built on `base_agent.py`
- `rag/` — ingestion, retrieval, reranking, embeddings, pipelines
- `context/` — context manager, memory, summarization, token budgets
- `guardrails/` — input/output/context guardrail modules
- `tools/` — `base_tool.py` contract + tool registry + magento/ticketing tools

## Hard rules

1. **Provider independence** — agents call the `base.py` interface only.
   Adding a provider never touches agent code.
2. **No LLM orchestration in API controllers** — the engine is invoked from
   services only.
3. **Tenant isolation everywhere** — RAG retrieval, memory and tools must
   filter by tenant from the principal, never from client data.
4. **Guardrails fail closed** — a failed guardrail blocks content.
5. **Tools are the only gateway** to integrations; every tool declares schema,
   auth, ownership validation, timeout and audit logging.
6. **No model/provider names hardcoded** — models resolve via the registry
   (purpose → agent override → tenant default → platform default).

## Testing

Every guardrail, agent decision path and tool authorization rule needs tests.
Mock providers (`tests/` fixtures) — no real API keys ever.
