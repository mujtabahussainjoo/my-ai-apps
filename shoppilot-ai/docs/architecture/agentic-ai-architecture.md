# Agentic AI Architecture

## Orchestration (LangGraph)

```mermaid
flowchart LR
    IN["Customer message"] --> IG["Input guardrails"]
    IG --> INTENT["Intent classification"]
    INTENT -->|order| OA["Order Agent"]
    INTENT -->|product| PA["Product Agent"]
    INTENT -->|policy / knowledge| PLA["Policy (RAG) Agent"]
    INTENT -->|support| SA["Support Agent"]
    INTENT -->|complex| ESC["Escalation Agent"]
    OA --> OG["Output guardrails"]
    PA --> OG
    PLA --> OG
    SA --> OG
    ESC --> OG
    OG --> OUT["Response"]
    ESC --> TICKET["Support ticket + human handoff"]
```

### State

Orchestration state is a typed Pydantic object (`app/ai/orchestration/state.py`)
carrying: conversation identity, tenant context, classified intent, messages,
agent outputs, tool results, guardrail verdicts and token accounting.
Checkpointing persists state per conversation turn.

### Orchestrator responsibilities

- Conditional routing after intent classification
- Sequential and parallel agent execution where appropriate
- Retry with backoff for transient provider failures, per-agent timeouts
- Human-in-the-loop gates for sensitive actions (cancellation, refunds)
- Failure handling: an agent failure degrades to a structured fallback
  response, not a raw exception surfaced to the customer

## Agents

| Agent | Scope | Tools | Escalates when |
|---|---|---|---|
| Order | status, details, history, cancellation, returns, refunds | `magento_order_*`, `magento_order_cancel` | refund disputes, ambiguous ownership |
| Product | search, details, availability, price, stock, recommendations, comparison | `magento_product_search`, `magento_product_get` | no results + custom request |
| Policy (RAG) | policies, FAQs, guides, troubleshooting | `kb_retrieve` | policy conflict or gap |
| Support | technical support, troubleshooting, ticket creation | `ticket_create` | cannot resolve in N turns |
| Escalation | unresolved requests, conversation summarization, ticket creation, human routing | `ticket_create`, `conversation_summarize` | — |

Agents are **configured, not hardcoded**: instructions, models, allowed tools
and guardrails come from `config/agents/*.md` and the database-backed agent
configuration surfaced in the admin dashboard (versioned, publishable).
