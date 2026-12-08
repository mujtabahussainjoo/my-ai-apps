# System Architecture

ShopPilot AI is a multi-tenant, AI-powered e-commerce assistant platform. It
separates the customer-facing AI engine, the enterprise administration
console, platform integrations and infrastructure into independent layers.

## High-level view

```mermaid
flowchart TB
    subgraph Storefront["E-Commerce Storefront (Magento)"]
        WIDGET["Chat Widget"]
    end

    subgraph Edge["Edge"]
        NGINX["Nginx Reverse Proxy"]
    end

    subgraph Frontend["Frontend"]
        DASH["Next.js Admin Dashboard"]
    end

    subgraph Backend["FastAPI Backend"]
        APIREST["REST API /api/v1"]
        APIGQL["GraphQL /graphql"]
        SVC["Application Services"]
        subgraph AI["AI Engine"]
            ORCH["LangGraph Orchestrator"]
            AGENTS["Agents: Order · Product · Policy · Support · Escalation"]
            RAG["RAG Pipeline"]
            GR["Guardrails"]
            CTX["Context Manager"]
        end
        TOOLS["Tool Security Layer"]
        PROV["LLM Provider Abstraction"]
    end

    subgraph Data["Data Layer"]
        PG[("PostgreSQL + pgvector")]
        RD[("Redis: cache · broker · limiter")]
    end

    subgraph External["External"]
        MAG["Magento REST/GraphQL APIs"]
        LLM["OpenAI · Anthropic · Gemini · Ollama"]
        TICKET["Ticketing Systems"]
    end

    WIDGET --> NGINX --> APIREST
    DASH --> NGINX --> APIREST
    DASH --> NGINX --> APIGQL
    APIREST --> SVC
    APIGQL --> SVC
    SVC --> ORCH
    ORCH --> AGENTS
    ORCH --> CTX
    AGENTS --> GR
    AGENTS --> TOOLS
    AGENTS --> PROV
    RAG --> PG
    SVC --> PG
    SVC --> RD
    TOOLS --> MAG
    TOOLS --> TICKET
    PROV --> LLM
    WORKER["Celery Worker"] --> PG
    WORKER --> RD
```

## Request lifecycle (chat message)

1. **Ingest** — chat widget posts to `/api/v1/chat` with session + tenant identity.
2. **Input guardrails** — prompt injection, PII, spam and size limits run before any LLM call.
3. **Context assembly** — context manager loads recent messages + summary within token budget.
4. **Intent classification** — orchestrator routes to Order/Product/Policy/Support agent.
5. **Agent execution** — the agent uses tools (through the tool security layer) and/or RAG retrieval.
6. **Output guardrails** — PII leakage, hallucination and policy checks on the generated response.
7. **Persistence + analytics** — messages, tool executions, token usage and latency are recorded; a correlation ID spans the whole trace.
8. **Response** — streamed back to the widget; feedback can be attached afterwards.

## Key principles

| Principle | Realization |
|---|---|
| Clean architecture | API layer → service layer → repository layer → domain models |
| SOLID / DRY | Provider & integration abstractions; single business-logic path shared by REST + GraphQL |
| Multi-tenancy | Every entity carries `tenant_id`; tenant resolved from the authenticated principal, never from client input |
| Defense in depth | Guardrails are layered: input, context, tool, output |
| 12-factor | All configuration via environment variables (`pydantic-settings`) |
| Observability | Structured JSON logs, correlation IDs, metrics, OpenTelemetry-ready |

## Module map

| Directory | Responsibility |
|---|---|
| `backend/app/api` | Thin REST/GraphQL controllers |
| `backend/app/services` | Application services (business workflows) |
| `backend/app/domain` | Domain models & entities per bounded context |
| `backend/app/ai` | Agents, orchestration, RAG, guardrails, context, providers, tools |
| `backend/app/integrations` | External systems (Magento first; Shopify/WooCommerce extensible) |
| `backend/database` | SQLAlchemy models, repositories, Alembic migrations |
| `backend/evaluation` | Datasets, evaluators, regression harness |
| `frontend/admin-dashboard` | Next.js enterprise administration console |
| `frontend/chat-widget` | Embeddable customer chat widget |
| `infrastructure` | Docker, nginx, monitoring |
