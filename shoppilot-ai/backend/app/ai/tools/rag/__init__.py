"""``kb_retrieve`` — real knowledge-base retrieval tool (Phase 5)."""

from __future__ import annotations

import uuid
from typing import cast

from pydantic import BaseModel, Field

from app.ai.rag.reranking import Reranker
from app.ai.rag.retrieval import Retriever
from app.ai.tools.base_tool import Tool, ToolContext, ToolResult


class KbRetrieveInput(BaseModel):
    """Input schema for ``kb_retrieve``."""

    query: str = Field(min_length=2, max_length=500)
    collection_id: str | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)


class KbRetrieveTool(Tool):
    """Tenant-scoped hybrid retrieval over the knowledge base."""

    name = "kb_retrieve"
    description = "Retrieve relevant knowledge-base chunks for a question."
    input_model = KbRetrieveInput
    idempotent = True

    async def execute(self, ctx: ToolContext, params: BaseModel) -> ToolResult:
        """Retrieve + rerank, returning payload-ready chunks with citations."""
        typed = cast("KbRetrieveInput", params)
        collection_id = uuid.UUID(typed.collection_id) if typed.collection_id else None
        retriever = Retriever(ctx.db)
        collection = await retriever.get_collection(ctx.tenant_id, collection_id)
        if collection is None:
            return ToolResult(
                ok=False,
                error_code="configuration_error",
                error_message=(
                    "No knowledge collection is configured for this store yet. "
                    "Upload policy documents in the admin dashboard."
                ),
            )
        top_k = typed.top_k or collection.top_k
        results = await retriever.retrieve(
            tenant_id=ctx.tenant_id,
            query=typed.query,
            collection=collection,
            top_k=top_k,
        )
        reranked = await Reranker().rerank(typed.query, results, top_k=top_k)
        return ToolResult(
            ok=True,
            data={
                "chunks": [c.to_payload() for c in reranked],
                "collection_id": str(collection.id),
            },
        )
