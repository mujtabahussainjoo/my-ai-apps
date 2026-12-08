# Implementation Status

Tracker per §23 of the master spec (`Follow.md`). Update after every phase
or meaningful feature change.

**Master spec:** `Follow.md` · **Phases:** §21 · **Definition of done:** §23

---

## Phase 1 — Architecture and Foundation

**Status: ✅ COMPLETE — validated**

Stack verified live (2026-12-05): all 6 services healthy
(backend/worker/postgres/redis health-checked; frontend 200; nginx proxying
`/api` + dashboard). Migration `0001_initial` applied (`vector` extension
enabled). Worker round-trip verified (`worker.heartbeat` task executed via
Redis broker). Backend: ruff + format + `mypy --strict` + 7 pytest passed.
Frontend: eslint + tsc + 5 vitest passed + `next build` succeeded. Compose
dev + prod configs validated (`docker compose config -q`).

| Feature | Status | Files | Notes |
|---|---|---|---|
| Repository / folder structure | ✅ | monorepo tree | per master spec §4 |
| Root + scoped AGENTS.md | ✅ | `AGENTS.md`, `backend/**`, `frontend/**`, `infrastructure/AGENTS.md` | 11 files |
| Architecture documentation | ✅ | `docs/architecture/*` (6), `docs/{api,database,security,deployment,ai,development}/*`, 3 ADRs | Mermaid diagrams included |
| Environment configuration | ✅ | `.env.example` (documented), `backend/app/core/config.py` | pydantic-settings; prod refuses missing secrets |
| Docker infrastructure | ✅ | `infrastructure/docker/{backend,worker,frontend}.Dockerfile`, `docker-compose.yml`, `docker-compose.prod.yml`, `infrastructure/nginx/default.conf` | non-root, healthchecks, prod overrides |
| PostgreSQL + pgvector setup | ✅ | compose `pgvector/pgvector:pg16`, migration `0001_initial` | `CREATE EXTENSION vector` |
| Redis setup | ✅ | compose `redis:7-alpine` | cache/broker/limiter |
| FastAPI initialization | ✅ | `backend/app/main.py` + core modules | app factory, CORS, middleware |
| Health checks | ✅ | `/api/health`, `/api/health/ready` (DB + Redis probes) | structured error envelope |
| Next.js initialization | ✅ | `frontend/admin-dashboard` | Next 16, TS, Tailwind, TanStack Query, status page wired to live API |
| CI pipeline | ✅ | `.github/workflows/ci.yml` | lint/type/test/build for both stacks + docker job |
| Rate limiting + correlation IDs | ✅ | `backend/app/core/middleware.py` | sliding window, X-Correlation-ID |
| Structured JSON logging | ✅ | `backend/app/core/logging.py` | structlog |
| Celery worker wiring | ✅ | `app/worker.py`, `infrastructure/docker/worker.Dockerfile` | real celery app, queues, heartbeat task |

**Tests:** backend 7 passed (`tests/api/test_health.py`); frontend 5 passed
(`tests/unit/*`). Ruff + mypy --strict clean. (Phase 2 supersedes the backend
count — see below.)

**Deliverable:** both applications start via Docker Compose. ✅ Validated.

## Phase 2 — Backend Core

**Status: ✅ COMPLETE — validated**

| Feature | Status | Files | Notes |
|---|---|---|---|
| Database models (all §13 entities) | ✅ | `database/models/{identity,tenancy,ai_config,operations,knowledge}.py` | 31 tables: users/roles/permissions/sessions, tenants/stores/integrations, providers/credentials/models/agents/versions/prompts/guardrails, conversations/messages/summaries, tool executions, tickets, feedback, KB collections/documents/chunks, evaluation datasets/runs/results, app/audit logs |
| Alembic migrations | ✅ | `database/migrations/versions/*` | autogenerate wired to `Base.metadata`; upgrade/downgrade/up verified |
| Authentication | ✅ | `app/core/security.py`, `app/services/auth_service.py`, `routers/auth.py` | bcrypt hashes, DB-backed sessions (hashed tokens, TTL, revocation), HTTP-only cookie + CSRF double-submit, password change revokes sessions |
| RBAC | ✅ | `app/core/rbac.py`, `app/api/dependencies.py` | 6 roles × permission matrix, deny-by-default, `require_permission` dependency factory; principal always from session |
| Tenant management API | ✅ | `routers/tenants.py` | create (platform admin), scoped list/get, update, tenant users create/list |
| Store management API | ✅ | `routers/stores.py` | CRUD + pagination/filter, soft delete, tenant ownership enforced (403 cross-tenant) |
| GraphQL (Strawberry) | ✅ | `app/api/graphql/{context,types,schema}.py` | `/graphql`; shares AuthService/StoreService/TenantService; typed error unions; cookie auth |
| Repositories + services | ✅ | `database/repositories/*`, `app/services/{auth,tenant,store}_service.py` | services are framework-agnostic (REST + GraphQL share them) |
| Dev seed | ✅ | `scripts/seed_dev_data.py` | idempotent demo tenant/admin/stores; prod-guarded |

**Live validation (Docker):** migration applied (31 tables); `admin@demo.io`
login → `me` → tenant-scoped store list → CSRF-protected store creation →
GraphQL `me`/`stores` all verified against the running stack. Backend gates:
ruff + format + `mypy --strict` + 25 pytest (unit + API incl. GraphQL).
Frontend gates unchanged: eslint, vitest 5, tsc, build.

## Phase 3 — AI Provider Management

**Status: ✅ COMPLETE — validated**

| Feature | Status | Files | Notes |
|---|---|---|---|
| Provider abstraction + registry | ✅ | `app/ai/providers/{base,registry}.py` | neutral LLMRequest/LLMResponse/LLMProvider; `register_provider` extension point; adapters normalize SDK errors into ProviderError |
| OpenAI adapter | ✅ | `openai_provider.py` | async SDK, complete + stream + health |
| Anthropic adapter | ✅ | `anthropic_provider.py` | Messages API, system split, streaming |
| Gemini adapter | ✅ | `gemini_provider.py` | google-genai aio client |
| Ollama adapter | ✅ | `ollama_provider.py` | local server, chat API |
| OpenAI-compatible adapter | ✅ | `openai_compatible_provider.py` | custom base URL (vLLM/gateways) |
| Model registry + purposes | ✅ | `app/services/model_service.py` | 6 purposes; resolution agent-override → tenant default → platform default; explicit `ConfigurationError` when unconfigured |
| Encrypted credential storage | ✅ | `SecretCipher` (core/security.py), `ProviderCredential` | Fernet at rest, masked previews only, plaintext never returned; dev fallback key deterministic, prod requires `ENCRYPTION_KEY` |
| Rotation + deletion | ✅ | `provider_service.update_provider/delete_provider` | PATCH with api_key rotates; delete cascades credential + models |
| Connection testing + health | ✅ | `test_connection`, adapters' `health_check` | live probe; explicit "No API key configured" error; tenant-scoped |
| REST endpoints | ✅ | `routers/ai.py` | `/api/v1/ai/providers{,/{id},/{id}/test,/{id}/models}`, `/api/v1/ai/models/{id}`, `/api/v1/ai/meta` |

**Live validation (Docker):** create → masked preview `sk-…6789` (plaintext
absent from responses) → connection test (fake key → `unreachable`) → model
registered with purpose default → key rotation → scope-checked delete. Gates:
ruff + format + `mypy --strict` + 37 pytest. Adapters always mocked in tests —
no real API keys required.

## Phase 4 — Agentic AI Engine

**Status: ✅ COMPLETE — validated**

| Feature | Status | Files | Notes |
|---|---|---|---|
| LangGraph graph + typed state | ✅ | `app/ai/orchestration/{state,graph}.py` | typed `AgentState`, classify → conditional route → agent → END; deps bound per turn (no globals) |
| Intent classification | ✅ | `app/ai/orchestration/intent.py` | LLM-based (JSON prompt) with deterministic rule fallback when no model configured |
| Context manager | ✅ | `app/ai/context/{context_manager,token_manager}.py` | recent-messages-within-budget assembly, rolling summaries persisted to `conversation_summaries`, per-message persistence |
| Order agent | ✅ | `app/ai/agents/__init__.py` | order lookup via tools, confirmation-gated cancellation (pending action persisted on the conversation) |
| Product agent | ✅ | 〃 | catalog search via tools, grounded answers |
| Policy agent | ✅ | 〃 | KB-grounded (degrades explicitly until Phase 5 RAG lands) |
| Support agent | ✅ | 〃 | real ticket creation + conversation summarization |
| Escalation agent | ✅ | 〃 | summarize → ticket → human handoff |
| Tool registry + security | ✅ | `app/ai/tools/{base_tool,registry}.py`, `tools/ticketing/`, `tools/magento/` | schema validation, agent allowlist, tenant ownership, confirmation gates, timeouts, audit rows (`tool_executions`) on every run |
| LLM client | ✅ | `app/ai/orchestration/llm_client.py` | purpose resolution via ModelService + ProviderService; graceful `available()` check |
| Instructions loader | ✅ | `app/ai/agents/instructions.py` | DB `agent_configs` → `config/agents/*.md` → builtin |
| Chat turn endpoint | ✅ | `routers/chat.py`, `app/services/chat_service.py` | `/api/v1/chat` (auth principals; widget keys land in Phase 8), messages + usage persisted, cross-tenant store check |
| Conversations API | ✅ | `routers/conversations.py` | paginated list + full message history, tenant ownership enforced |

**Live validation (Docker):** "Where is my order?" → order agent → structured
degradation (Magento unconfigured); "cancel order #123456" → confirmation
gate → "confirm" → audited tool run → structured degradation; support request
→ real support ticket created; conversation + 6 messages browsable via
`/conversations`. Gates: ruff + format + `mypy --strict` + 60 pytest
(intent, tool security incl. timeout/allowlist/confirmation, graph routing,
chat persistence). No API keys required — LLM mocked, rule classifier real.

## Phase 5 — Guardrails and RAG

**Status: ✅ COMPLETE — validated**

| Feature | Status | Files | Notes |
|---|---|---|---|
| Input guardrails | ✅ | `app/ai/guardrails/{base,input_guardrails}.py` | prompt-injection, jailbreak, PII (masked in context), spam, size — deterministic regex/heuristics, fail closed |
| Output guardrails | ✅ | `output_guardrails.py` | PII leakage, secret-shaped content (sk-/AKIA/JWT/keys), grounding check (deterministic token overlap) |
| Policy enforcement | ✅ | `policy_enforcement.py` | tenant `guardrail_policies` → `config/guardrails/default_policies.yaml` fallback; wired into ChatService (input before orchestration, output before persist) |
| Guardrail security tests | ✅ | `tests/guardrails/test_guardrails.py` | injection/jailbreak/PII/secret probe datasets + grounding checks (26 tests) — the §17 security regression suite |
| Embeddings | ✅ | `app/ai/rag/embeddings/__init__.py` | `HashingEmbeddingProvider` (real feature-hashing, 256-dim, offline/consistent) + `OpenAIEmbeddingProvider` when configured |
| Document ingestion | ✅ | `app/ai/rag/{ingestion,pipelines}/` | parse (PDF/DOCX/TXT/MD), clean, sliding-window chunking with overlap, embed, store; status + errors surfaced |
| pgvector storage | ✅ | migration `a1b2c3d4e5f6` | `embedding vector` column on document_chunks (dimension-free), synced on ingestion; JSON embeddings everywhere for portability |
| Hybrid retrieval | ✅ | `app/ai/rag/retrieval/__init__.py` | vector + lexical channels fused via RRF; similarity threshold; **unconditional tenant filter** (cross-tenant probe test) |
| Reranking | ✅ | `app/ai/rag/reranking/__init__.py` | coverage + phrase-bonus reranker (LLM reranker slots in via model registry) |
| kb_retrieve tool | ✅ | `app/ai/tools/rag/__init__.py` | real tool through the security layer; structured configuration error when no collection |
| Grounded PolicyAgent | ✅ | `app/ai/agents/__init__.py` | answer only from retrieved context with citations; honest retrieval-text fallback when the LLM is unconfigured |
| Knowledge-base API | ✅ | `routers/knowledge_base.py` | collections CRUD, document upload (multipart) + inline ingestion, status, delete, retrieval-test with scores |
| Celery task | ✅ | `app/ai/rag/pipelines/tasks.py` | `rag.ingest_document` registered in the worker (verified in worker logs) |

**Live validation (Docker):** collection created → policies.md uploaded →
inline ingestion completed (2 chunks) → retrieval-test returned the refund
chunk (score 0.52); chat "What is your refund policy?" → policy intent →
grounded answer quoting the actual retrieved policy text + citation
(`policies.md #0`, score 0.77); injection probe → HTTP 400
`guardrail_blocked`; PII sanitized into context. Gates: ruff + format +
`mypy --strict` + 93 pytest.

## Phase 6 — Admin Dashboard

**Status: ✅ COMPLETE — validated (Evaluations UI intentionally deferred to Phase 9 with its runner)**

| Feature | Status | Files | Notes |
|---|---|---|---|
| Backend support APIs | ✅ | `routers/{agents,guardrails,analytics,logs,prompts}.py` | agent configs (DB→file→builtin), guardrail policy GET/PUT + events, real SQL aggregates for overview, tool-execution/audit log browsing, prompt templates + versioning/publish |
| Design system | ✅ | `src/components/ui/*` | Button/Card/Input/Textarea/Select/Badge/Skeleton + shared PageHeader/EmptyState/ErrorState; dark/light theme with persistence |
| API client + auth store | ✅ | `src/lib/api.ts`, `src/stores/auth-store.ts` | CSRF header on mutations, cookie sessions, role→capability map |
| Auth UI | ✅ | `(auth)/login/page.tsx`, `hooks/use-require-auth.ts` | server-verified session guard, error states, logout |
| Dashboard shell | ✅ | `(dashboard)/layout.tsx` | responsive sidebar (capability-filtered), header, dark-mode toggle, mobile menu |
| Overview | ✅ | `overview/page.tsx` | live metrics: conversations, resolution/escalation rates, tokens, tool success rate, 7-day message chart, agent-usage bars (30s auto-refresh) |
| AI Providers | ✅ | `ai-providers/page.tsx` | provider CRUD, masked credentials, rotation, connection test, per-provider model registry with purposes/defaults |
| Knowledge Base | ✅ | `knowledge-base/page.tsx` | collections CRUD, document upload + ingestion status, retrieval test with scores |
| Conversations | ✅ | `conversations/page.tsx` | paginated list + full message transcript with intents/agents/latency |
| Agent Playground | ✅ | `playground/page.tsx` | live chat against `/api/v1/chat` with intent/agent/degradation/citation badges |
| Agents | ✅ | `agents/page.tsx` | instructions editing (DB override), enable/disable, allowed-tools badges |
| Guardrails | ✅ | `guardrails/page.tsx` | effective policy editor + recent guardrail events |
| Logs | ✅ | `logs/page.tsx` | tool-execution audit table with status filter + pagination |
| Stores | ✅ | `stores/page.tsx` | store CRUD, default/active toggles |
| Settings | ✅ | `settings/page.tsx`, `routers/users.py` | profile + password change (session revocation); **admin user management**: tenant-scoped user list + invite with role picker, gated by `tenants:write`; platform-only roles (super_admin / platform admin) refused for tenant admins; **tenant branding**: logo upload/remove (`PUT/DELETE /tenants/{id}/logo`, `MediaService`, magic-byte sniffing PNG/JPEG/WEBP ≤2 MB, served with ETag via `GET /tenants/{id}/logo`), sidebar + login use custom logo with default mark fallback |

**Validation:** eslint clean, tsc clean, vitest passing, `next build` ships 12
routes; live through nginx: login → all 11 pages return 200, analytics/
agents/guardrails/logs/prompts APIs return real data. All pages consume real
backend APIs — no fake metrics; empty states are honest.

## Phase 7 — Magento Integration

**Status: ✅ COMPLETE — validated against a live stub; real-store credential flow ready**

| Feature | Status | Files | Notes |
|---|---|---|---|
| Commerce adapter abstraction | ✅ | `app/integrations/ecommerce/base.py` | neutral DTOs (CommerceOrder/Product) + `CommerceAdapter` contract; Shopify/WooCommerce plug in without touching agents/tools |
| Magento REST adapter | ✅ | `app/integrations/ecommerce/magento/__init__.py` | httpx + Bearer integration token: orders (entity/increment id), cancel, creditmemo refund, RMA return (graceful when RMA module off), product search/get, inventory source-items, customer, store config; error normalization (auth/connection/404) |
| Adapter factory + resolution | ✅ | `app/integrations/ecommerce/__init__.py` | store from conversation → tenant default; credentials decrypted per call; structured `ConfigurationError` when unconfigured |
| Encrypted credentials | ✅ | `app/services/store_integration_service.py` | Fernet at rest, masked previews (`stu…oken`), rotation timestamps, delete |
| Integration endpoints | ✅ | `routers/stores.py` | PUT/GET (masked) credentials, save+test, live connection test, delete — tenant ownership enforced |
| Real tools via security layer | ✅ | `app/ai/tools/magento/__init__.py` | order get/list, cancel (confirmation-gated), refund + return (confirmation-gated), product search/get, inventory check, store config — 9 registered tools |
| Health + audit | ✅ | `mark_health` | last check/status/error persisted to `store_integrations` for the dashboard |
| Honest degraded answers | ✅ | agents | when the LLM is unconfigured but tools retrieved real data, agents summarize the actual orders/products (never fake fluency) |

**Live validation (Docker):** stub Magento server (host.docker.internal) →
save+test returned `reachable` → chat "Where is my order?" listed the real
stub orders (000000007 processing, 000000008 complete) → "Is the Coffee Mug
available?" returned the real product (in stock, $19.99) — all through the
tool security layer with audit rows. Adapter tests use a mocked httpx
transport (respx): auth failures, refused cancellations, refunds, RMA, store
config. Gates: ruff + format + `mypy --strict` + 109 pytest.

## Phase 8 — Chat Widget

**Status: ✅ COMPLETE — validated live end-to-end**

| Feature | Status | Files | Notes |
|---|---|---|---|
| Widget keys | ✅ | `Store.widget_public_key`, `routers/stores.py` | generated on store create, rotation endpoint (old key invalidates immediately), exposed as `widget_key` in StoreOut (public, not secret) |
| Widget API | ✅ | `app/api/rest/v1/routers/widget.py` | `X-Widget-Key` auth → store/tenant resolution: `GET /widget/config` (branding), `POST /widget/chat` (SSE), `GET /widget/conversations/{session}` (history), `POST /widget/feedback` |
| SSE streaming | ✅ | widget router | events `meta` (intent/agent) → `delta` (validated content chunks) → `done` (message_id, citations, usage, required_details, suggestions); guardrail blocks stream as `error` events |
| Quick replies + conversation starters | ✅ | `app/ai/suggestions/` (SuggestionService, IntentBasedSuggestions, SuggestionGenerator, SuggestionValidator, catalog), `chat_service.py`, `widget.py`, `chatbot_bridge.py`, widget app (`QuickReplyChip/Container/SuggestedPrompts/SuggestedActions`) | dynamic, contextual chips per turn: predefined eCommerce catalog (products/orders/shipping/returns/payments/support) selected by domain + conversation stage + auth state (fast path, no LLM); LLM-generated 3–5 suggestions (strict JSON, purpose `suggestions` falling back to the conversation model) for ambiguous turns; structural + privacy validation (2–6 words, dedupe, no PII/order ids, guests never get account-bound actions → login-first chips); agent-contextual chips merged first; static sets cached; predefined fallback if LLM fails; conversation starters on the welcome bubble |
| Order privacy gate | ✅ | `agents/__init__.py` OrderAgent, `chatbot_bridge.py`, MyCommerce Chatbot module | order details only for a verified owner: guests (even with volunteered name/email) get the privacy + login ask; a logged-in customer asking for a specific order gets it fetched via `magento_order_get` and ownership verified (account id **or** guest-checkout email match) before any disclosure — mismatched orders are refused without leaking contents; identity arrives from the Magento storefront session (customer_id + customer_email in bridge context) |
| Structured detail collection (guests) | ✅ | `app/ai/context/details.py`, `chat_service.py`, `agents/__init__.py`, widget app | agents emit a `required_details` form (Name + Email, JSON spec) instead of prose when details are needed (support ticket contact for guests); widget renders labeled fields and submits values; emails are extracted pre-PII-masking and reused (e.g. ticket contact); repeated asks shrink to missing fields only; "what are the details?"-style follow-ups re-emit the form instead of a prose list (non-inquiry turns are not hijacked) |
| Streaming + persistence fix | ✅ | `middleware.py`, `database/session.py`, widget router | rewrote middleware as **pure ASGI** (BaseHTTPMiddleware breaks yield-dependency teardown for streaming); explicit commit inside the SSE generator (FastAPI skips teardown after streaming) |
| Customer feedback | ✅ | `CustomerFeedback` | thumbs on assistant messages; message.feedback updated; failures silent for the customer |
| Branding | ✅ | store.settings | primary_color / welcome_message / agent_name per store |
| Widget app | ✅ | `frontend/chat-widget/` | React + Vite IIFE bundle (`widget.js`): floating launcher, chat window, streaming consumption, session persistence (localStorage), feedback buttons, error handling, mobile responsive, brandable colors |
| Embedding | ✅ | `index.html`, `infrastructure/docker/widget.Dockerfile` | `<script src="…/widget.js" data-widget-key="wpk_…" data-api-base="…">` mounts on any page; compose service on :3001 with CORS |
| Tests | ✅ | `tests/api/test_widget.py` (6), widget `tests/unit/*` (9) | key auth, rotation invalidation, SSE parsing (meta/delta/done/error), guardrail-blocked stream, history, feedback; UI component tests |
| Guest order flow tests | ✅ | `tests/agents/test_details.py`, `tests/agents/test_chat_flow.py`, `tests/integration/test_magento_{tools,adapter}.py` | detail extraction (email/name, no false positives), structured ask, email-scoped lookup via mocked Magento, no-identity → no data (privacy) |

**Live validation (Docker):** widget key rotated via dashboard → `GET /widget/config`
returned branding → `POST /widget/chat` streamed the grounded refund-policy
answer (SSE) → conversation + 2 messages persisted (history endpoint) →
feedback recorded. Fixed two real bugs: (1) FastAPI never tears down
yield-dependencies after StreamingResponse — pure-ASGI middleware + explicit
in-stream commit; (2) widget healthcheck bound to localhost (IPv6) — pinned
to 127.0.0.1. Gates: ruff + `mypy --strict` + 115 pytest; widget build
clean (9 tests).

## Phase 9 — Evaluation and Production Hardening

**Status: ✅ COMPLETE — validated live (evaluation gate, metrics, load test)**

| Feature | Status | Files | Notes |
|---|---|---|---|
| Evaluation datasets (versioned YAML) | ✅ | `backend/evaluation/datasets/*.yaml`, `loader.py` | 4 built-in datasets: agents routing, rag retrieval, llm grounded answers, security probes; schema-validated loader |
| Evaluators (pure functions) | ✅ | `backend/evaluation/evaluators/{rag,llm_eval,agents,security,registry}.py` | deterministic token-overlap scoring (content tokens, stopwords, plural normalization); category registry is an extension point |
| Runner | ✅ | `backend/evaluation/runner.py` | pure orchestration (executor → artifact → evaluator), per-case error isolation, aggregate metrics + pass rate |
| Executors bound to the live app | ✅ | `app/services/evaluation_service.py` | chat categories run real orchestration turns via ChatService (guardrails included; blocks become structured artifacts), rag runs real hybrid retrieval, grounded checks re-retrieve context content |
| Run persistence | ✅ | `EvaluationRun`/`EvaluationResult` rows | one run per execution + per-case metric rows; status/configuration/started/completed tracked |
| Evaluations API | ✅ | `routers/evaluations.py` | dataset sync (idempotent upsert), run execution, runs list/detail; RBAC `evaluations:read/write` |
| Celery task | ✅ | `app/services/evaluation_tasks.py` | `evaluation.run_dataset` on the `evaluations` queue |
| Regression gate | ✅ | `evaluation/regression/gate.py`, `config/evaluation/thresholds.yaml` | per-category minimums + maximums (lower-is-better); missing metrics fail explicitly; verdicts persisted in run configuration |
| CLI gate | ✅ | `scripts/eval_gate.py` | checks latest completed run per dataset; exit 1 blocks promotion |
| Reports | ✅ | `evaluation/reports/render.py` | markdown + JSON (gate verdicts, per-case metrics) |
| Security probes | ✅ | `security_probes.yaml` + `tests/guardrails/` | injection/jailbreak/PII/secret probes as first-class dataset cases; §17 suite stays a unit-test regression net |
| Metrics + scraping | ✅ | `app/core/metrics.py`, `routers/metrics.py`, `middleware.py` | Prometheus text format at `GET /api/metrics`: HTTP req/latency, chat turns by intent, guardrail blocks, tool executions, LLM tokens, worker task outcomes, evaluation runs; route-template labels (bounded cardinality) |
| Redis-backed rate limiting | ✅ | `app/core/middleware.py` (`RedisRateLimiter`), `RATE_LIMIT_BACKEND` | fixed-window INCR+EXPIRE shared across replicas; degrades to in-memory on Redis failure |
| Performance indexes | ✅ | migration `c4d5e6f7a8b9_performance_indexes` | conversation lookup, message history, tool audit browsing, evaluation runs, document status polling (verified in pg) |
| Load test | ✅ | `scripts/load_test.py` | async concurrency harness, latency percentiles, error budget (exit non-zero) |
| Monitoring configs | ✅ | `infrastructure/monitoring/{prometheus.yml,grafana-dashboard.json}` | scrape config + dashboard (requests, latency, chat intents, tools, tokens, task failures) |
| Docker production config | ✅ | `backend.Dockerfile`, `docker-compose.prod.yml` | repo `config/` shipped into the image (evaluation thresholds + guardrail defaults); prod passes `RATE_LIMIT_BACKEND=redis` + `ENCRYPTION_KEY` |
| Deployment documentation | ✅ | `docs/deployment/production-deployment.md`, `docs/ai/evaluation-framework.md` | release verification: health, evaluation gate, load test; index/upgrade path notes |

**Live validation (Docker, full stack up):** migration applied (6 indexes
verified); `python -m scripts.seed_eval_data` ingested the fixture policy
corpus through the real pipeline (3 documents completed); all 4 datasets ran
through the live API — agents intent/routing 1.0, security attack-resistance
1.0 (injection + jailbreak blocked, PII masked, secrets not leaked), rag
context recall 1.0, llm grounded answers relevance 1.0 / hallucination 0.21 —
`scripts.eval_gate` PASSED across all four; load test 200 req / 0 errors.
Two real bugs found and fixed during validation: (1) `config/` was missing
from the backend image so thresholds silently loaded empty — gate now really
enforces; (2) chat artifacts exposed `response`/citation-metadata while
evaluators expect `answer`/context content — executor now maps both.
Gates: ruff + format + `mypy --strict` + 149 pytest; eslint + tsc +
vitest 3 + `next build` (14 routes incl. Evaluations page); compose dev +
prod validated.

**Frontend:** `evaluations/page.tsx` — dataset list with run buttons, latest
report (metric cards, per-case table, gate verdicts), run history +
persisted-result drill-down; nav entry capability-gated (`evaluations`).

---

## Outstanding issues

1. Playwright not yet installed (Phase 6 E2E).
2. Prod compose validated with placeholder secrets only; real secrets come
   from the deployment environment (never committed).
3. GraphQL mutations do not enforce CSRF yet (cookie-auth reads only).
4. Provider LLM streaming: providers expose `stream()` but the chat turn
   validates the full response with output guardrails before streaming it
   to the widget (deliberate trade-off, documented; provider-level token
   streaming can replace chunked re-emission when guardrails support it).
5. OpenTelemetry tracing is configured at the settings level only
   (`OTEL_EXPORTER_OTLP_ENDPOINT`); no tracer wiring yet — logs + metrics +
   correlation IDs cover §16 today.

## Next steps

1. All phases (1–9) complete. Remaining: optional E2E (Playwright), OTEL
   tracer wiring, and production rollout using
   `docs/deployment/production-deployment.md`.

## Magento integration (MyCommerce) — connected live

| Piece | Status | Notes |
|---|---|---|
| Chatbot bridge endpoint | ✅ | `POST /api/v1/chatbot/message` (`routers/chatbot_bridge.py`) implements the MyCommerce AI service contract: `{message, conversation_id, history, context, details?}` → `{reply, suggestions, conversation_id, handoff, required_details?}`; Bearer widget-key auth; guardrail blocks/turn errors return 200 + safe reply (contract rule: storefront falls back on non-2xx) |
| Magento REST credentials | ✅ | "API-created Store" integration: `http://my-commerce.localhost` + admin token (encrypted at rest); connection test `reachable` |
| Container networking | ✅ | compose `extra_hosts`: `my-commerce.localhost:host-gateway` on backend + worker |
| Real catalog answers | ✅ | storefront chat `Recommend headphones` → `source: "ai"` with the 3 real Magento products (SKU/price/stock); conversation id stays stable across turns |
| Deterministic search query | ✅ | `ProductAgent._search_query` strips filler words for the no-LLM LIKE search ("Recommend headphones" → "headphones") |
| Tests | ✅ | `tests/api/test_chatbot_bridge.py` (auth, contract shape, guardrail-block behavior); backend suite 152 passed |

**Token note:** the configured Magento token is a short-lived admin JWT
(~4 h). For a permanent credential create a Magento Integration
(System → Extensions → Integrations → grant Catalog + Orders read access →
activate → copy token) and re-save it in the dashboard
(Stores → API-created Store → credentials), or rotate via the API.

## Module structure audit + admin tracking (Phase 9 hardening addendum)

| Area | Structure | Admin UI |
|---|---|---|
| Evaluation | `backend/evaluation/` complete (datasets, evaluators, metrics/aggregate.py, regression gate, reports, fixtures) + README | Evaluations page ✅ |
| Guardrails | `backend/app/ai/guardrails/` complete + `config/guardrails/` | Guardrails page ✅ |
| Observability | **new** `backend/observability/` (metrics façade + snapshot, tracing helpers, health), `infrastructure/monitoring/` (+ prometheus-rules.yml alerting) + README | **new** Observability page (live counter snapshot + dependency health, 30s refresh) |
| Fine-tuning | **new** `backend/finetuning/` (JSONL dataset export with PII redaction, JSON run registry) + API `/api/v1/finetuning/*` + README | **new** Fine-tuning page (export datasets, register/track external runs) |

Endpoints: `GET /api/v1/observability/snapshot` (analytics:read);
`/api/v1/finetuning/*` (finetuning:read/write permissions added; tenant
admins + platform admins). Nav entries are capability-gated, so they appear
automatically per role. Backend suite: 160 tests passing.
