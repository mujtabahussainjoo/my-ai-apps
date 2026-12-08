# MASTER DEVELOPMENT PROMPT: Production-Grade AI E-Commerce Assistant Platform

## 1. ROLE & EXPECTATIONS

Act as a Principal Software Architect, Senior Python Backend Engineer, Senior React/Next.js Engineer, AI/ML Engineer, DevOps Engineer, Security Architect and QA Automation Engineer.

Your responsibility is to design and develop a complete, production-grade, enterprise-ready AI E-Commerce Assistant Platform.

Do not build this as a simple chatbot or proof of concept.

Build a modular, scalable, secure and extensible AI commerce platform following enterprise software engineering standards, clean architecture, SOLID principles, separation of concerns, domain-driven design where appropriate, and 12-factor application principles.

The application must be deployable using Docker and Docker Compose.

**Reference architecture:** Use the attached architecture diagram as the functional and architectural reference. Study its components, processing flow, specialized agents, guardrails, context management, orchestration, tool security, Magento integration, response validation, feedback, escalation and evaluation layers.

Do not simply reproduce the diagram visually. Implement the underlying architecture in actual software.

## 2. PRODUCT VISION

Build an intelligent AI-powered commerce assistant that can be integrated into Magento storefronts and other e-commerce platforms.

The assistant should understand customer questions, retrieve relevant information, execute authorized business operations and provide accurate responses.

### Example customer interactions

- Where is my order?
- Cancel my order.
- I want to return a product.
- What is your refund policy?
- Is this product available?
- Recommend a laptop under ₹50,000.
- Compare these two products.
- Why is my checkout failing?
- What are the available shipping options?
- Create a support ticket.
- Can you recommend a product based on my requirements?

### Core product capabilities

1. Intelligent conversational AI.
2. Multi-agent architecture.
3. LLM provider and model management.
4. RAG-based knowledge retrieval.
5. E-commerce platform integrations.
6. Product discovery and recommendations.
7. Order management.
8. Customer support automation.
9. Secure tool execution.
10. Configurable guardrails.
11. Conversation and context management.
12. LLM monitoring and analytics.
13. AI evaluation and continuous improvement.
14. Human escalation and support ticket creation.

The platform must support multiple stores, tenants and configurations without mixing their data.

---

# 3. TECHNOLOGY STACK

Use the following technologies unless a strong architectural reason requires an alternative. Document any deviation.

## Frontend

- Framework: Next.js (latest stable version)
- Library: React
- Language: TypeScript
- UI: Tailwind CSS
- Components: shadcn/ui
- State management: Zustand or Redux Toolkit
- Server state: TanStack Query
- Form management: React Hook Form
- Validation: Zod
- Charts: Recharts
- API communication: Axios or Fetch
- Authentication: Secure session-based authentication
- Testing: Vitest and Playwright

Use Next.js App Router.

Create a completely separate frontend application.

## Backend

- Language: Python 3.12+
- Framework: FastAPI
- API documentation: OpenAPI / Swagger
- REST API: FastAPI routers
- GraphQL: Strawberry GraphQL
- Validation: Pydantic v2
- ORM: SQLAlchemy 2.x
- Database migrations: Alembic
- AI orchestration: LangGraph
- LLM integrations: Provider abstraction layer
- HTTP client: HTTPX
- Async processing: AsyncIO
- Logging: Structured JSON logging
- Testing: Pytest
- Code quality: Ruff, MyPy

The backend must expose both REST and GraphQL APIs.

REST and GraphQL must use the same application services and business logic. Never duplicate business logic between API implementations.

## Database and infrastructure

- Primary database: PostgreSQL
- Vector search: PostgreSQL with pgvector
- Cache: Redis
- Background jobs: Celery with Redis, where asynchronous jobs are required
- Containerization: Docker
- Orchestration for local development: Docker Compose
- Reverse proxy: Nginx
- Monitoring: Prometheus and Grafana
- Error tracking: Sentry-compatible integration
- CI/CD: GitHub Actions

## AI providers

Create an extensible provider architecture supporting:

- OpenAI
- Anthropic Claude
- Google Gemini
- Ollama (local LLM)
- Additional OpenAI-compatible providers

The system must support different models for different use cases.

Examples:

- Main conversation model
- Intent classification model
- Embedding model
- Reranking model
- Evaluation model
- Summarization model

Do not hardcode any model or provider.

---

# 4. REPOSITORY STRUCTURE

Create a professional monorepo with strict separation between frontend, backend, infrastructure, documentation and AI configuration.

Use the following as the initial target structure. Expand it where necessary.

```text
ecommerce-ai-platform/
│
├── frontend/
│   ├── admin-dashboard/
│   │   ├── public/
│   │   ├── src/
│   │   │   ├── app/
│   │   │   │   ├── (auth)/
│   │   │   │   ├── (dashboard)/
│   │   │   │   │   ├── overview/
│   │   │   │   │   ├── tenants/
│   │   │   │   │   ├── stores/
│   │   │   │   │   ├── ai-providers/
│   │   │   │   │   ├── models/
│   │   │   │   │   ├── agents/
│   │   │   │   │   ├── prompts/
│   │   │   │   │   ├── knowledge-base/
│   │   │   │   │   ├── guardrails/
│   │   │   │   │   ├── conversations/
│   │   │   │   │   ├── analytics/
│   │   │   │   │   ├── evaluations/
│   │   │   │   │   ├── logs/
│   │   │   │   │   ├── integrations/
│   │   │   │   │   └── settings/
│   │   │   │   ├── layout.tsx
│   │   │   │   └── globals.css
│   │   │   ├── components/
│   │   │   │   ├── ui/
│   │   │   │   ├── dashboard/
│   │   │   │   ├── forms/
│   │   │   │   ├── charts/
│   │   │   │   └── shared/
│   │   │   ├── features/
│   │   │   ├── hooks/
│   │   │   ├── lib/
│   │   │   ├── services/
│   │   │   ├── stores/
│   │   │   ├── types/
│   │   │   └── middleware.ts
│   │   ├── tests/
│   │   ├── Dockerfile
│   │   └── package.json
│   │
│   └── chat-widget/
│       ├── src/
│       │   ├── components/
│       │   ├── hooks/
│       │   ├── services/
│       │   ├── types/
│       │   └── styles/
│       ├── tests/
│       ├── Dockerfile
│       └── package.json
│
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── api/
│   │   │   ├── rest/
│   │   │   │   └── v1/
│   │   │   ├── graphql/
│   │   │   │   ├── schema.py
│   │   │   │   ├── queries/
│   │   │   │   ├── mutations/
│   │   │   │   └── types/
│   │   │   └── dependencies.py
│   │   │
│   │   ├── core/
│   │   │   ├── config.py
│   │   │   ├── security.py
│   │   │   ├── exceptions.py
│   │   │   ├── logging.py
│   │   │   ├── middleware.py
│   │   │   └── constants.py
│   │   │
│   │   ├── domain/
│   │   │   ├── tenants/
│   │   │   ├── customers/
│   │   │   ├── conversations/
│   │   │   ├── orders/
│   │   │   ├── products/
│   │   │   ├── agents/
│   │   │   └── knowledge_base/
│   │   │
│   │   ├── services/
│   │   │   ├── conversation_service.py
│   │   │   ├── tenant_service.py
│   │   │   ├── model_service.py
│   │   │   ├── configuration_service.py
│   │   │   └── escalation_service.py
│   │   │
│   │   ├── ai/
│   │   │   ├── providers/
│   │   │   │   ├── base.py
│   │   │   │   ├── openai_provider.py
│   │   │   │   ├── anthropic_provider.py
│   │   │   │   ├── gemini_provider.py
│   │   │   │   ├── ollama_provider.py
│   │   │   │   └── registry.py
│   │   │   │
│   │   │   ├── orchestration/
│   │   │   │   ├── graph.py
│   │   │   │   ├── state.py
│   │   │   │   ├── router.py
│   │   │   │   └── workflows/
│   │   │   │
│   │   │   ├── agents/
│   │   │   │   ├── base_agent.py
│   │   │   │   ├── order_agent/
│   │   │   │   ├── product_agent/
│   │   │   │   ├── policy_agent/
│   │   │   │   ├── support_agent/
│   │   │   │   └── escalation_agent/
│   │   │   │
│   │   │   ├── rag/
│   │   │   │   ├── ingestion/
│   │   │   │   ├── retrieval/
│   │   │   │   ├── reranking/
│   │   │   │   ├── embeddings/
│   │   │   │   └── pipelines/
│   │   │   │
│   │   │   ├── context/
│   │   │   │   ├── context_manager.py
│   │   │   │   ├── memory_manager.py
│   │   │   │   ├── summarizer.py
│   │   │   │   └── token_manager.py
│   │   │   │
│   │   │   ├── guardrails/
│   │   │   │   ├── input_guardrails.py
│   │   │   │   ├── output_guardrails.py
│   │   │   │   ├── pii_detection.py
│   │   │   │   ├── prompt_injection.py
│   │   │   │   ├── toxicity.py
│   │   │   │   ├── hallucination.py
│   │   │   │   └── policy_enforcement.py
│   │   │   │
│   │   │   ├── tools/
│   │   │   │   ├── base_tool.py
│   │   │   │   ├── magento/
│   │   │   │   ├── ticketing/
│   │   │   │   └── registry.py
│   │   │   │
│   │   └── integrations/
│   │       ├── ecommerce/
│   │       │   ├── magento/
│   │       │   ├── shopify/
│   │       │   └── woocommerce/
│   │       ├── ticketing/
│   │       └── external_services/
│   │
│   ├── database/
│   │   ├── models/
│   │   ├── repositories/
│   │   ├── migrations/
│   │   └── session.py
│   │
│   ├── evaluation/
│   │   ├── datasets/
│   │   ├── evaluators/
│   │   ├── metrics/
│   │   ├── regression/
│   │   └── reports/
│   │
│   ├── tests/
│   │   ├── unit/
│   │   ├── integration/
│   │   ├── api/
│   │   ├── agents/
│   │   ├── rag/
│   │   ├── guardrails/
│   │   └── e2e/
│   │
│   ├── scripts/
│   ├── pyproject.toml
│   └── Dockerfile
│
├── config/
│   ├── agents/
│   ├── prompts/
│   ├── guardrails/
│   ├── models/
│   └── evaluation/
│
├── docs/
│   ├── architecture/
│   ├── api/
│   ├── database/
│   ├── deployment/
│   ├── security/
│   ├── ai/
│   └── development/
│
├── infrastructure/
│   ├── docker/
│   ├── nginx/
│   ├── monitoring/
│   └── scripts/
│
├── .github/
│   └── workflows/
│
├── .env.example
├── .gitignore
├── docker-compose.yml
├── docker-compose.prod.yml
├── Makefile
├── README.md
├── AGENTS.md
└── LICENSE
```

You may improve this structure, but maintain clear separation of responsibilities.

---

# 5. BACKEND ARCHITECTURE

Build the backend using modular architecture.

The backend must not become a single large FastAPI application containing all business logic.

### REST API

Implement versioned endpoints.

Examples:

```text
/api/v1/auth/
/api/v1/tenants/
/api/v1/stores/
/api/v1/chat/
/api/v1/conversations/
/api/v1/agents/
/api/v1/models/
/api/v1/providers/
/api/v1/configurations/
/api/v1/guardrails/
/api/v1/knowledge-base/
/api/v1/evaluations/
/api/v1/analytics/
/api/v1/logs/
/api/v1/integrations/
```

Include:

- Request validation.
- Response schemas.
- Pagination.
- Filtering.
- Sorting.
- Authentication.
- Authorization.
- Rate limiting.
- Standardized error handling.
- API versioning.
- OpenAPI documentation.

### GraphQL API

Implement GraphQL using Strawberry.

Provide:

- Queries.
- Mutations.
- Input types.
- Output types.
- Authentication context.
- Authorization checks.
- Pagination.
- Error handling.
- DataLoader/batching where necessary.

Expose GraphQL at:

```text
/graphql
```

REST and GraphQL must share the same service and repository layers.

---

# 6. ADMIN DASHBOARD AND CONFIGURATION MANAGEMENT

This is one of the most important parts of the application.

Create a premium, modern enterprise SaaS dashboard.

The dashboard should have a professional design similar to modern AI SaaS platforms.

Use a consistent design system, responsive layouts, reusable components, dark/light modes, loading states, empty states and error states.

## Required dashboard modules

### A. Overview Dashboard

Display:

- Total conversations.
- Active conversations.
- AI resolution rate.
- Human escalation rate.
- Total LLM requests.
- Token consumption.
- Estimated AI cost.
- Average response time.
- Error rate.
- Agent usage.
- Provider/model usage.
- Recent activity.

### B. AI Provider Configuration

Allow administrators to configure:

- Provider name.
- Provider type.
- API key.
- API base URL.
- Organization/project identifiers where applicable.
- Enabled/disabled status.
- Default provider.
- Connection testing.
- Provider health.

API keys must never be returned in plaintext after saving.

Use encrypted-at-rest secret storage. Support rotation and deletion.

Never expose API keys in frontend JavaScript, logs, API responses or browser storage.

### C. Model Configuration

Allow configuration of:

- Provider.
- Model name.
- Model identifier.
- Temperature.
- Top P.
- Maximum output tokens.
- Timeout.
- Retry configuration.
- Streaming support.
- Context window.
- Cost per input token.
- Cost per output token.
- Model purpose.
- Enabled status.

Support different models for different AI tasks.

Provide a default model configuration and per-agent model overrides.

### D. Agent Management

Administrators should be able to:

- Create agents.
- Edit agents.
- Enable/disable agents.
- Assign models.
- Configure agent instructions.
- Configure allowed tools.
- Set execution limits.
- Set agent-specific guardrails.
- View execution history.
- Test agents.

### E. Prompt Management

Build a prompt management system.

Support:

- System prompts.
- Agent-specific prompts.
- Version control.
- Prompt templates.
- Variables.
- Prompt testing.
- Prompt publishing.
- Rollback.
- Prompt evaluation.

Store prompts separately from application code.

### F. Guardrails Configuration

Provide a configurable guardrails dashboard.

Support:

- Prompt injection detection.
- Jailbreak detection.
- PII detection and masking.
- Toxic content detection.
- Sensitive information filtering.
- Input length limits.
- Output validation.
- Unsupported claims detection.
- Hallucination checks.
- Business policy enforcement.
- Tool authorization.

Allow administrators to configure rules and enable/disable supported guardrails.

### G. Knowledge Base / RAG Management

Allow administrators to:

- Upload PDF, DOCX, TXT and Markdown documents.
- Manage knowledge collections.
- Configure chunk size and overlap.
- Select embedding models.
- Trigger document ingestion.
- View ingestion status.
- View document metadata.
- Delete documents.
- Test retrieval.
- View retrieved chunks and relevance scores.
- Configure reranking.
- Configure top-K.
- Configure similarity thresholds.

Use PostgreSQL with pgvector initially.

Support hybrid search and metadata filtering.

### H. Conversation Management

Display:

- Customer conversations.
- Conversation history.
- Customer identifiers.
- Intent classification.
- Agent selected.
- Model used.
- Token usage.
- Response time.
- Tool calls.
- Retrieved documents.
- Escalation status.
- Feedback.

Provide conversation search and filtering.

### I. Logs and Monitoring

Create dedicated monitoring pages.

Capture:

- Application logs.
- API request logs.
- LLM request logs.
- Agent execution logs.
- Tool execution logs.
- Guardrail events.
- Errors and exceptions.
- Token usage.
- Latency.
- Provider failures.
- Retry attempts.

Support filtering by tenant, conversation, provider, model, agent, severity and date range.

Implement correlation IDs and trace IDs.

Do not log secrets, raw API keys or unnecessary customer PII.

### J. Evaluation Dashboard

Display:

- Answer correctness.
- Faithfulness.
- Context relevance.
- Retrieval precision.
- Retrieval recall.
- Answer relevance.
- Hallucination rate.
- Guardrail pass rate.
- Tool execution success rate.
- Regression test results.

Allow administrators to run evaluation datasets against different models, prompts and agent versions.

---

# 7. AI AGENT ARCHITECTURE

Use LangGraph for orchestration.

Implement specialized agents with separate responsibilities.

## Order Agent

Responsibilities:

- Order status.
- Order details.
- Order history.
- Cancellation requests.
- Return initiation.
- Refund status.

## Product Agent

Responsibilities:

- Product search.
- Product details.
- Availability.
- Price.
- Stock.
- Product recommendations.
- Product comparisons.

## Policy / RAG Agent

Responsibilities:

- Return policies.
- Refund policies.
- Shipping policies.
- Warranty.
- FAQs.
- Company documentation.
- Troubleshooting guides.

## Support Agent

Responsibilities:

- Technical support.
- Troubleshooting.
- Customer assistance.
- Ticket creation.

## Escalation Agent

Responsibilities:

- Detect unresolved requests.
- Analyze failed conversations.
- Summarize conversation history.
- Create support tickets.
- Route requests to human agents.

## Intent Classification and Orchestrator

Responsibilities:

- Understand customer intent.
- Identify required agent.
- Determine execution sequence.
- Manage multi-agent workflows.
- Maintain shared execution state.
- Handle failures.
- Return structured results.

The orchestrator should support:

- Conditional routing.
- Sequential execution.
- Parallel execution where appropriate.
- Retry handling.
- Timeouts.
- Human-in-the-loop approval.
- Checkpointing.
- Conversation state persistence.

Do not create agents that simply wrap one LLM call without meaningful responsibility.

Use explicit interfaces and typed state.

---

# 8. AGENT MARKDOWN INSTRUCTIONS

Create separate instruction files for AI coding agents and runtime agent definitions.

## Development agent instruction files

Create:

```text
/AGENTS.md
/backend/AGENTS.md
/backend/app/ai/AGENTS.md
/backend/app/ai/agents/AGENTS.md
/backend/app/ai/guardrails/AGENTS.md
/backend/app/ai/rag/AGENTS.md
/backend/evaluation/AGENTS.md
/frontend/AGENTS.md
/frontend/admin-dashboard/AGENTS.md
/frontend/chat-widget/AGENTS.md
/infrastructure/AGENTS.md
```

These files must explain:

- Responsibilities of the directory.
- Coding standards.
- Architecture restrictions.
- Naming conventions.
- Testing requirements.
- Security rules.
- Dependency management.
- Files that should not be modified without consideration.
- How the component integrates with other modules.

## Runtime AI agent definitions

Create separate Markdown files:

```text
config/agents/
    order_agent.md
    product_agent.md
    policy_agent.md
    support_agent.md
    escalation_agent.md
    orchestrator.md
```

Each agent definition must include:

- Agent name.
- Purpose.
- Responsibilities.
- Instructions.
- Input schema.
- Output schema.
- Allowed tools.
- Forbidden operations.
- Model configuration reference.
- Guardrail requirements.
- Failure handling.
- Escalation conditions.
- Example interactions.

Runtime agent instructions must be versioned and configurable from the admin dashboard.

---

# 9. GUARDRAILS AND AI SECURITY

Implement guardrails as independent, reusable modules.

## Input guardrails

- Prompt injection detection.
- Jailbreak detection.
- PII identification.
- Spam detection.
- Malicious input detection.
- Input validation.
- Maximum input size.
- Abuse prevention.

## Context guardrails

- Tenant isolation.
- Customer data authorization.
- Context size management.
- Untrusted document handling.
- Retrieved document validation.
- Token budget enforcement.

## Tool security

Every tool must have:

- Explicit input schema.
- Authentication.
- Authorization.
- Tenant ownership validation.
- Parameter validation.
- Execution timeout.
- Audit logging.
- Retry policy where safe.
- Business rule validation.

Never let an LLM directly execute unrestricted database queries or arbitrary API calls.

For sensitive actions such as cancellations, refunds and order modifications, enforce business authorization and customer ownership checks. Require confirmation or human approval where appropriate.

## Output guardrails

- PII leakage prevention.
- Secret detection.
- Hallucination checks.
- Unsupported claims filtering.
- Response schema validation.
- Business policy validation.
- Unsafe response filtering.

Use a defense-in-depth approach. Do not rely exclusively on LLM-based guardrails.

Create tests for every guardrail.

---

# 10. CONTEXT AND MEMORY MANAGEMENT

Implement a dedicated context manager.

Responsibilities:

- Conversation history.
- Recent message management.
- Conversation summarization.
- Customer context.
- Session management.
- Token budget calculation.
- Context window management.
- Long conversation handling.
- Memory retrieval.
- Context persistence.

Support configurable token budgets per model.

Avoid sending the complete conversation history on every request.

Store conversation messages and summaries in PostgreSQL.

Support tenant-specific context isolation and configurable retention policies.

---

# 11. RAG ARCHITECTURE

Implement a complete RAG pipeline.

Required components:

1. Document ingestion.
2. Document parsing.
3. Text cleaning.
4. Metadata extraction.
5. Chunking.
6. Embedding generation.
7. Vector storage.
8. Hybrid retrieval.
9. Metadata filtering.
10. Reranking.
11. Context construction.
12. Grounded answer generation.
13. Citation generation.

Support configurable:

- Chunk size.
- Chunk overlap.
- Embedding model.
- Retrieval top-K.
- Similarity threshold.
- Reranking model.
- Retrieval strategy.

Implement retrieval evaluation separately.

---

# 12. E-COMMERCE INTEGRATION

Magento is the first supported integration.

Create an independent Magento adapter.

Support:

- Product API.
- Category API.
- Inventory API.
- Customer API.
- Order API.
- Shipment API.
- Invoice API.
- Refund API.
- Cart API.
- Store configuration.

Use Magento REST APIs initially and provide an extensible GraphQL integration where necessary.

All Magento operations must pass through the tool security layer.

Never allow the AI to bypass Magento business rules.

Support multiple Magento stores with independent credentials and configuration.

Design the integration framework so Shopify and WooCommerce can be added without modifying the core agent architecture.

---

# 13. DATABASE DESIGN

Use PostgreSQL with SQLAlchemy and Alembic.

Design normalized database models for:

- Users.
- Roles.
- Permissions.
- Tenants.
- Stores.
- Store integrations.
- API provider configurations.
- Encrypted provider credentials.
- Model configurations.
- Agent configurations.
- Agent versions.
- Prompt templates.
- Prompt versions.
- Guardrail policies.
- Conversations.
- Conversation messages.
- Conversation summaries.
- Tool executions.
- Knowledge collections.
- Documents.
- Document chunks.
- Embeddings.
- Evaluation datasets.
- Evaluation runs.
- Evaluation results.
- Application logs.
- Audit logs.
- Customer feedback.
- Support tickets.

Implement:

- Proper indexes.
- Foreign keys.
- Unique constraints.
- Timestamps.
- Soft deletion where appropriate.
- Tenant isolation.
- Database migrations.
- Transaction management.

Use PostgreSQL Row-Level Security or an equally robust tenant isolation strategy where appropriate.

Never trust a tenant ID supplied by the client without validating it against the authenticated principal.

---

# 14. AUTHENTICATION AND AUTHORIZATION

Implement secure authentication for the admin dashboard.

Support:

- User registration/invitation.
- Login.
- Logout.
- Session management.
- Password hashing.
- Password reset.
- Role-based access control.
- Tenant-level permissions.

Suggested roles:

- Super Admin.
- Tenant Admin.
- Developer.
- Support Agent.
- Analyst.
- Read-only User.

Protect administrative APIs and configuration operations.

Use secure, HTTP-only cookies where appropriate.

Implement CSRF protection for cookie-based authentication and secure CORS policies.

---

# 15. DOCKER AND ENVIRONMENT CONFIGURATION

Dockerization is mandatory.

Create separate Dockerfiles for:

- Next.js admin dashboard.
- Chat widget build where applicable.
- FastAPI backend.
- Background worker.

Create Docker Compose configurations for development and production.

Required services:

```text
frontend
backend
postgres
redis
worker
scheduler (if required)
nginx
```

Include pgvector support in PostgreSQL.

Configure:

- Health checks.
- Restart policies.
- Persistent volumes.
- Service dependencies.
- Internal networking.
- Environment variables.
- Resource considerations.
- Production build stages.
- Non-root containers.
- Graceful shutdown.

Provide:

```text
.env.example
docker-compose.yml
docker-compose.prod.yml
```

Do not commit actual secrets.

Document the purpose of every environment variable.

Include a clear setup guide.

Example environment variables:

```env
APP_ENV=development
APP_SECRET_KEY=
DATABASE_URL=
REDIS_URL=

OPENAI_API_KEY=
ANTHROPIC_API_KEY=
GOOGLE_API_KEY=

DEFAULT_LLM_PROVIDER=
DEFAULT_LLM_MODEL=

EMBEDDING_MODEL=
JWT_SECRET_KEY=
ENCRYPTION_KEY=

MAGENTO_BASE_URL=
MAGENTO_ACCESS_TOKEN=

LOG_LEVEL=INFO
```

This is only an example. Actual provider secrets should preferably be stored through the encrypted configuration management service rather than relying on static environment variables for tenant-level credentials.

---

# 16. OBSERVABILITY AND ANALYTICS

Implement production-grade observability.

Capture:

- Request metrics.
- Response latency.
- Error rates.
- LLM latency.
- Token consumption.
- Model costs.
- Agent execution duration.
- Tool execution duration.
- RAG retrieval performance.
- Provider availability.
- Background job failures.

Use structured logs.

Implement distributed tracing using OpenTelemetry where appropriate.

Create dashboards for operational and AI performance monitoring.

Every request should have a traceable correlation ID.

---

# 17. AI EVALUATION FRAMEWORK

Evaluation must be a first-class module, not an afterthought.

Create independent evaluation datasets and test runners.

Evaluate:

### RAG

- Context precision.
- Context recall.
- Context relevance.
- Faithfulness.

### LLM responses

- Answer correctness.
- Answer relevance.
- Hallucination rate.
- Instruction following.

### Agents

- Intent classification accuracy.
- Agent routing accuracy.
- Tool selection accuracy.
- Tool execution success.
- Workflow completion rate.

### Security

- Prompt injection resistance.
- Jailbreak resistance.
- PII leakage.
- Unauthorized tool execution.
- Cross-tenant data leakage.

Implement regression testing.

Every major change to prompts, models, agents or retrieval configuration should be testable against the evaluation datasets.

Generate evaluation reports and make them accessible through the dashboard.

---

# 18. FRONTEND DESIGN REQUIREMENTS

The dashboard must look like a premium enterprise AI SaaS application.

Do not create a basic Bootstrap-style administration panel.

Use:

- Professional sidebar navigation.
- Responsive header.
- Modern cards.
- Data tables.
- Charts.
- Configuration forms.
- Search and filtering.
- Modal dialogs.
- Toast notifications.
- Loading skeletons.
- Empty states.
- Error states.
- Confirmation dialogs.

### Design direction

- Clean enterprise UI.
- Modern AI SaaS visual language.
- Consistent typography.
- Professional spacing.
- Restrained use of gradients.
- Light and dark themes.
- Responsive desktop, tablet and mobile layouts.
- Accessible components.

### Important UI expectations

Every dashboard module must have a meaningful user interface.

Do not create placeholder buttons that do nothing.

Do not use hardcoded analytics as if they were real production metrics.

Connect the frontend to actual backend APIs.

Provide realistic demo seed data only in development environments and clearly identify it as demo data.

Build a separate embeddable customer-facing chat widget.

The widget should support:

- Streaming responses.
- Conversation history.
- Loading indicators.
- Error handling.
- Feedback.
- Mobile responsiveness.
- Configurable branding.
- Session persistence.

---

# 19. TESTING STRATEGY

Create tests at every architectural layer.

### Backend

- Unit tests.
- Service tests.
- Repository tests.
- API tests.
- REST tests.
- GraphQL tests.
- Agent tests.
- Guardrail tests.
- RAG tests.
- Integration tests.
- Security tests.

### Frontend

- Component tests.
- Form validation tests.
- API integration tests.
- Authentication tests.
- Dashboard workflow tests.
- Playwright E2E tests.

### Infrastructure

- Docker build validation.
- Container health checks.
- Database migration validation.
- Environment configuration validation.

Use mocks for external LLM providers and e-commerce services in automated tests.

Do not require real API keys to execute the basic test suite.

Add a CI pipeline that runs linting, type checks, tests, security checks and builds.

---

# 20. CODING STANDARDS

Enforce the following rules:

1. Follow SOLID principles.
2. Follow DRY and KISS.
3. Use dependency injection.
4. Use typed interfaces.
5. Keep controllers thin.
6. Keep business logic inside service/domain layers.
7. Keep database operations inside repositories where appropriate.
8. Avoid circular imports.
9. Avoid global mutable state.
10. Avoid hardcoded configuration.
11. Use asynchronous operations where appropriate.
12. Implement consistent exception handling.
13. Use structured logging.
14. Write meaningful docstrings.
15. Follow consistent naming conventions.
16. Keep functions focused and small.
17. Avoid unnecessary abstractions.
18. Avoid monolithic files.
19. Avoid duplicated code.
20. Write tests for critical business functionality.

Never use fake implementations merely to make an endpoint appear functional.

If a third-party integration is not configured, return an explicit, well-structured configuration error.

---

# 21. DEVELOPMENT EXECUTION STRATEGY

Do not attempt to generate the entire platform in one uncontrolled code-generation step.

Work incrementally.

First inspect the repository and reference architecture.

Then create the architecture documentation and repository structure.

Implement the application in the following phases.

## Phase 1: Architecture and Foundation

- Repository setup.
- Folder structure.
- Root and scoped AGENTS.md files.
- Architecture documentation.
- Environment configuration.
- Docker infrastructure.
- PostgreSQL setup.
- Redis setup.
- FastAPI initialization.
- Next.js initialization.
- CI pipeline.
- Health checks.

Deliverable: Both applications should start successfully using Docker Compose.

## Phase 2: Backend Core

- Database models.
- Alembic migrations.
- Authentication.
- RBAC.
- Tenant management.
- Store management.
- REST APIs.
- GraphQL APIs.
- Repository and service layers.

Deliverable: Functional backend foundation.

## Phase 3: AI Provider Management

- Provider abstraction.
- OpenAI integration.
- Anthropic integration.
- Gemini integration.
- Ollama integration.
- Model registry.
- Configuration management.
- Secure API key storage.
- Connection testing.
- Provider health checks.

Deliverable: Administrators can configure providers and models from the dashboard.

## Phase 4: Agentic AI Engine

- LangGraph orchestration.
- Intent classification.
- Context manager.
- Order agent.
- Product agent.
- Policy/RAG agent.
- Support agent.
- Escalation agent.
- Agent configuration.
- Tool registry.
- Workflow persistence.

Deliverable: Functional multi-agent conversational engine.

## Phase 5: Guardrails and RAG

- Input guardrails.
- Output guardrails.
- Prompt injection detection.
- PII detection.
- Tool security.
- Document ingestion.
- Embeddings.
- pgvector.
- Hybrid retrieval.
- Reranking.
- Response grounding.

Deliverable: Secure, retrieval-augmented AI workflows.

## Phase 6: Admin Dashboard

- Dashboard overview.
- Authentication UI.
- Provider management.
- Model management.
- Agent management.
- Prompt management.
- Guardrails management.
- Knowledge base management.
- Conversation monitoring.
- Logs.
- Analytics.
- Evaluation dashboard.

Deliverable: Functional enterprise administration interface.

## Phase 7: Magento Integration

- Magento credentials.
- API adapter.
- Product operations.
- Inventory operations.
- Order operations.
- Customer operations.
- Return/refund workflows.
- Store configuration.

Deliverable: Working Magento-connected AI assistant.

## Phase 8: Chat Widget

- Embeddable UI.
- Conversation sessions.
- Streaming.
- Customer context.
- Agent routing.
- Feedback.
- Error handling.

Deliverable: Customer-facing AI shopping assistant.

## Phase 9: Evaluation and Production Hardening

- Automated evaluation.
- Regression testing.
- Security testing.
- Performance testing.
- Rate limiting.
- Observability.
- Database optimization.
- Docker production configuration.
- Deployment documentation.

Deliverable: Production-ready deployment candidate.

---

# 22. ARCHITECTURE DOCUMENTATION

Create the following documentation before or alongside implementation:

```text
docs/
    architecture/
        system-architecture.md
        backend-architecture.md
        frontend-architecture.md
        agentic-ai-architecture.md
        rag-architecture.md
        guardrails-architecture.md
        data-flow.md
        sequence-diagrams.md

    database/
        database-schema.md
        entity-relationship.md

    api/
        rest-api.md
        graphql-api.md

    security/
        security-model.md
        authentication.md
        authorization.md
        secrets-management.md
        threat-model.md

    deployment/
        local-development.md
        docker-deployment.md
        production-deployment.md

    ai/
        agent-design.md
        model-management.md
        prompt-management.md
        evaluation-framework.md

    development/
        coding-standards.md
        testing-strategy.md
        contribution-guide.md
```

Use Mermaid diagrams for:

- System architecture.
- Request lifecycle.
- Intent classification.
- Agent orchestration.
- RAG pipeline.
- Guardrail pipeline.
- Tool execution.
- Authentication.
- Database relationships.

Document important architecture decisions using ADRs (Architecture Decision Records).

---

# 23. DEFINITION OF DONE

A phase is not complete merely because its files have been generated.

For every phase:

1. Code must be implemented.
2. Imports must resolve.
3. Dependencies must be installed and pinned appropriately.
4. Type checking must pass.
5. Linting must pass.
6. Tests must pass.
7. Database migrations must work.
8. Docker images must build.
9. Health checks must pass.
10. Documentation must be updated.

Do not leave important features as TODOs, empty classes, placeholder methods or mock-only implementations.

If a feature cannot be completed because credentials or external services are unavailable, implement its real integration interface, clearly document the dependency, and provide a testable mock for development.

Maintain a project implementation tracker.

Example:

```text
IMPLEMENTATION_STATUS.md
```

Track:

- Phase.
- Feature.
- Status.
- Files created.
- Tests written.
- Tests passed.
- Outstanding issues.
- Next steps.

---

# 24. IMPORTANT EXECUTION INSTRUCTIONS FOR THE CODING AGENT

Follow these instructions strictly:

1. First inspect the attached architecture image.
2. Inspect the existing repository before creating or overwriting files.
3. If the repository already contains code, preserve working functionality.
4. Prepare the complete architecture and folder structure.
5. Create root and directory-specific AGENTS.md files.
6. Create architecture documentation.
7. Implement one phase at a time.
8. Run tests after each meaningful implementation.
9. Fix errors before proceeding.
10. Never silently skip a failed test.
11. Never expose secrets.
12. Never hardcode API keys or provider credentials.
13. Never place backend business logic in Next.js.
14. Never place LLM orchestration inside API controllers.
15. Never couple the AI engine directly to Magento.
16. Use a provider abstraction to switch LLM models without rewriting agents.
17. Ensure REST and GraphQL share application services.
18. Ensure tenant-level data isolation.
19. Keep development and production configurations separate.
20. Keep the application deployable through Docker Compose.
21. Update implementation documentation after every phase.
22. Do not claim production readiness without passing the relevant tests and security checks.

If the task is too large for one execution session, finish the current logical unit, update the implementation tracker and continue from the next incomplete phase in subsequent sessions.

## FINAL EXPECTED RESULT

Build a complete enterprise AI commerce platform with:

- Separate Next.js frontend.
- Separate FastAPI backend.
- REST and GraphQL APIs.
- PostgreSQL and pgvector.
- Redis.
- LangGraph multi-agent orchestration.
- Multiple LLM providers.
- Configurable models.
- Secure API key management.
- Configurable prompts.
- Input and output guardrails.
- RAG knowledge base.
- Context and memory management.
- Magento integration.
- Embeddable customer chat widget.
- Admin dashboard.
- Logs and monitoring.
- AI evaluation framework.
- Automated tests.
- Dockerfiles for all applications and services.
- Docker Compose development and production configurations.
- CI/CD.
- Complete technical documentation.
- Root and scoped AGENTS.md instructions.

**The final goal is to create a reusable, extensible AI commerce SaaS platform that can serve multiple e-commerce businesses, not a Magento-specific chatbot.**

Start with Phase 1. Inspect, plan, document and implement. Do not stop after generating the folder structure. Continue implementing the actual application phase by phase, validating every deliverable along the way.