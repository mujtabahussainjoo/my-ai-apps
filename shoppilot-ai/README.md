# ShopPilot AI Platform

Enterprise AI E-Commerce Assistant Platform — a multi-tenant, AI-powered
commerce assistant for Magento storefronts (extensible to Shopify and
WooCommerce), with a LangGraph multi-agent engine, RAG knowledge base,
configurable guardrails and an enterprise admin dashboard.

## Feature overview

- **Multi-agent AI engine** — Order, Product, Policy (RAG), Support and
  Escalation agents orchestrated by LangGraph with typed state, retries and
  human-in-the-loop gates.
- **Provider abstraction** — OpenAI, Anthropic, Gemini, Ollama and any
  OpenAI-compatible provider; per-purpose models (conversation, intent,
  embedding, reranking, evaluation, summarization).
- **RAG knowledge base** — document ingestion (PDF/DOCX/TXT/MD), chunking,
  embeddings in PostgreSQL pgvector, hybrid retrieval, reranking, citations.
- **Guardrails** — prompt-injection, jailbreak, PII, toxicity, hallucination
  and policy enforcement layered across input, context, tools and output.
- **Admin dashboard** — Next.js enterprise console for providers, models,
  agents, prompts, guardrails, knowledge base, conversations, logs,
  analytics and evaluations.
- **Observability** — structured JSON logs, correlation IDs, health checks,
  Prometheus/Grafana configs, Sentry/OTEL-ready.

## Quick start

```bash
cp .env.example .env
docker compose up -d --build
docker compose exec backend python -m alembic -c database/alembic.ini upgrade head
```

| Service | URL |
|---|---|
| Admin dashboard | http://localhost:3000 |
| Backend API | http://localhost:8000 (docs at `/api/docs`) |
| Health / Readiness | http://localhost:8000/api/health · `/api/health/ready` |
| Nginx entrypoint | http://localhost |

Full guide: `docs/deployment/local-development.md`.

## Development

```bash
make help          # all targets
make up            # full stack
make backend-test  # pytest (no API keys required)
make frontend-test # vitest
```

Validation gates: backend `ruff` + `mypy --strict` + `pytest`; frontend
`eslint` + `tsc` + `vitest` + `next build`; CI runs all of these plus Docker
builds (`.github/workflows/ci.yml`).

## Documentation

- Architecture: `docs/architecture/system-architecture.md`
- ADRs: `docs/adr/`
- Database: `docs/database/database-schema.md`
- Security: `docs/security/security-model.md`
- AI: `docs/ai/`
- Deployment: `docs/deployment/`
- Implementation status: `IMPLEMENTATION_STATUS.md`

## License

See `LICENSE`.
