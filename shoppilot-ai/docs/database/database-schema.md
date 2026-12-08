# Database Schema

PostgreSQL with SQLAlchemy 2.x (async) and Alembic migrations.

## Entity groups (Phase 2 implements them; this is the target schema)

| Group | Tables |
|---|---|
| Identity | users, roles, permissions, user_roles |
| Tenancy | tenants, stores, store_integrations |
| AI config | provider_configs, provider_credentials (encrypted), model_configs, agent_configs, agent_versions, prompt_templates, prompt_versions, guardrail_policies |
| Conversations | conversations, conversation_messages, conversation_summaries |
| Operations | tool_executions, support_tickets, customer_feedback |
| Knowledge | knowledge_collections, documents, document_chunks (pgvector), embeddings |
| Evaluation | evaluation_datasets, evaluation_runs, evaluation_results |
| Observability | application_logs, audit_logs |

## Conventions

- `id` UUID primary keys; `created_at`/`updated_at` timestamps on all tables.
- Soft deletion (`deleted_at`) where history must survive (documents,
  conversations, configurations).
- Tenant columns (`tenant_id`) with FK to tenants + composite indexes
  `(tenant_id, <lookup column>)` on hot paths.
- Row-level security (Postgres RLS) applied in Phase 9 as defense in depth;
  primary isolation is enforced by repository-level tenant filters resolved
  from the authenticated principal.

## ER overview

```mermaid
erDiagram
    tenants ||--o{ stores : owns
    tenants ||--o{ users : has
    tenants ||--o{ provider_configs : configures
    provider_configs ||--o{ provider_credentials : holds
    provider_configs ||--o{ model_configs : offers
    tenants ||--o{ conversations : owns
    conversations ||--o{ conversation_messages : contains
    conversations ||--o| conversation_summaries : summarized_by
    tenants ||--o{ agent_configs : defines
    agent_configs ||--o{ agent_versions : versions
    tenants ||--o{ prompt_templates : defines
    prompt_templates ||--o{ prompt_versions : versions
    tenants ||--o{ knowledge_collections : owns
    knowledge_collections ||--o{ documents : contains
    documents ||--o{ document_chunks : chunked_into
    conversations ||--o{ tool_executions : recorded
    conversations ||--o{ support_tickets : escalates
```
