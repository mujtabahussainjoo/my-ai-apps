# ADR-0002: PostgreSQL + pgvector as the vector store

**Status:** Accepted · **Date:** 2026-12-05

## Context

The RAG pipeline needs vector similarity search with tenant-scoped metadata
filtering. Options: dedicated vector DB (Pinecone/Milvus/Qdrant) or pgvector.

## Decision

Use PostgreSQL with pgvector for embeddings initially, hybrid search
(vector + lexical) with metadata filtering, and reranking as a separate stage.

## Consequences

- One transactional database for relational + vector data; strong consistency
  for tenant isolation across both.
- Simpler ops and backups. Scale-out to a dedicated vector engine is isolated
  behind the retrieval interface (`app/ai/rag/retrieval`), so swapping engines
  later requires no agent changes.
- At very large corpus scale pgvector may become the bottleneck; revisit with
  HNSW index tuning in Phase 9 before considering a swap.
