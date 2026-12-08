# AGENTS.md — backend/app/ai/rag/

Document ingestion, chunking, embeddings, hybrid retrieval, reranking,
context construction, grounded generation with citations.

## Rules

- All vector rows carry `tenant_id`; retrieval filters unconditionally.
- Chunk size/overlap, embedding model, top-K, thresholds and reranking model
  are configuration, never constants.
- Ingestion runs as Celery tasks (async) with per-document status tracking.
- Grounded generation answers only from retrieved context and emits
  citations; unsupported claims are filtered downstream by output guardrails.
- Retrieval evaluation is separate (`backend/evaluation/`) — keep retrieval
  code testable without an LLM.
- Never import pgvector outside `embeddings/` and `retrieval/` internals.
