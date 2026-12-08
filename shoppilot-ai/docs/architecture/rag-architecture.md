# RAG Architecture

## Pipeline

```mermaid
flowchart TB
    subgraph Ingestion["Ingestion (async, Celery)"]
        UP["Upload PDF/DOCX/TXT/MD"] --> PARSE["Parse + clean"]
        PARSE --> META["Metadata extraction"]
        META --> CHUNK["Chunk (size + overlap)"]
        CHUNK --> EMB["Embedding model"]
        EMB --> VEC["pgvector storage"]
    end

    subgraph Retrieval["Retrieval (per query)"]
        Q["Query"] --> HBR["Hybrid search: vector + lexical"]
        HBR --> MF["Metadata filter (tenant, collection)"]
        MF --> THR["Similarity threshold"]
        THR --> RER["Reranking model"]
        RER --> CTX["Context construction (top-K)"]
        CTX --> GEN["Grounded answer generation"]
        GEN --> CIT["Citations"]
    end
```

## Configuration surface

| Knob | Default source | Overridable per |
|---|---|---|
| Chunk size / overlap | tenant settings | tenant, collection |
| Embedding model | model registry (purpose `embedding`) | tenant |
| Top-K / threshold | tenant settings | collection, agent |
| Reranking model | model registry (purpose `reranking`) | tenant |
| Retrieval strategy | hybrid (vector + trigram/lexical) | tenant |

## Guarantees

1. **Tenant isolation** — every vector row carries `tenant_id`; retrieval
   filters by tenant unconditionally (defense in depth with RLS in Phase 9).
2. **Grounding** — the Policy agent answers only from retrieved context with
   citations; unsupported claims are filtered by output guardrails.
3. **Separate retrieval evaluation** — context precision/recall metrics are
   computed by `backend/evaluation` against labeled datasets.
