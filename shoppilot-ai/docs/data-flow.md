# Data Flow

## 1 · Chat turn (end to end)

```mermaid
sequenceDiagram
    participant W as Chat Widget
    participant N as Nginx
    participant B as FastAPI
    participant G as Guardrails
    participant O as Orchestrator
    participant A as Agent
    participant T as Tools/Integrations
    participant P as LLM Provider
    participant DB as PostgreSQL

    W->>N: POST /api/v1/chat (message, session)
    N->>B: proxy + correlation ID
    B->>DB: load conversation, context, summary
    B->>G: input guardrails
    G-->>B: pass / blocked
    B->>O: classify intent + route
    O->>A: run agent (typed state)
    A->>P: LLM call (context trimmed to budget)
    A->>T: authorized tool call (optional)
    T-->>A: result
    A-->>O: structured output
    O->>G: output guardrails
    B->>DB: persist messages, usage, tool runs
    B-->>W: response (streamed)
```

## 2 · Configuration change (admin)

```mermaid
sequenceDiagram
    participant U as Admin
    participant D as Dashboard
    participant API as REST/GraphQL
    participant SVC as Service
    participant DB as PostgreSQL

    U->>D: edit provider/model/agent/prompt
    D->>API: authenticated mutation (session cookie + CSRF)
    API->>SVC: validate principal → tenant
    SVC->>DB: write (versioned, encrypted where secret)
    SVC-->>D: new version / audit entry
```

Secrets (provider API keys) are written encrypted-at-rest and are never read
back in plaintext by any API response.

## 3 · Document ingestion

Upload → Celery task → parse → chunk → embed → upsert vectors (pgvector) →
status surfaced in dashboard. Failures are recorded with reasons and are
retri individually.

## 4 · Evaluation

Run dataset → execute selected model/agent/prompt versions → score with
evaluators → persist evaluation run → dashboard report + regression diff.
