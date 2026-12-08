"""RAG pipeline tests: chunking, ingestion, hybrid retrieval, reranking."""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from app.ai.rag.ingestion import chunk_text, clean_text, parse_document
from app.ai.rag.pipelines import IngestionService
from app.ai.rag.reranking import Reranker
from app.ai.rag.retrieval import Retriever
from database.models import Document, KnowledgeCollection

POLICY_TEXT = (
    "Refund Policy\n\n"
    "We accept returns within 30 days of delivery. Refunds are processed "
    "within 5-7 business days after we receive the item. Shipping fees are "
    "non-refundable.\n\n"
    "Shipping Policy\n\n"
    "Standard shipping takes 3-5 business days. Express shipping arrives "
    "within 1-2 business days. International shipping may take up to 14 days.\n\n"
    "Warranty\n\n"
    "All electronics include a 12-month manufacturer warranty covering defects."
)


@pytest.fixture()
async def seeded_kb(session_factory: Any) -> dict[str, Any]:
    """Collection + ingested policy document."""
    async with session_factory() as session, session.begin():
        tenant_id = uuid.uuid4()
        collection = KnowledgeCollection(
            tenant_id=tenant_id, name="Policies", chunk_size=200, chunk_overlap=40
        )
        session.add(collection)
        await session.flush()
        document = Document(
            collection_id=collection.id,
            title="policies.md",
            mime_type="text/markdown",
            ingestion_status="pending",
            metadata_json={"raw_content": POLICY_TEXT},
        )
        session.add(document)
        await session.flush()
        await IngestionService(session).ingest_document(document.id)
        assert document.ingestion_status == "completed"
        assert (document.chunk_count or 0) > 0
        return {"tenant_id": tenant_id, "collection_id": collection.id}


def test_chunking_boundaries() -> None:
    text = clean_text("A" * 30 + ". " + "B" * 30 + ". " + "C" * 30)
    chunks = chunk_text(text, chunk_size=40, chunk_overlap=10)
    assert len(chunks) > 1
    assert all(len(c.content) <= 40 + 20 for c in chunks)  # boundary slack
    assert chunks[0].index == 0


def test_chunk_overlap_invalid() -> None:
    import pytest

    with pytest.raises(ValueError, match="chunk_overlap"):
        chunk_text("hello world", chunk_size=10, chunk_overlap=10)


def test_pdf_parsing() -> None:
    # Parse a minimal text via the txt path (PDF binary parsing needs a real file;
    # pypdf path is exercised in integration tests with Docker).
    text = parse_document("Hello PDF content", "text/plain", "note.txt")
    assert text == "Hello PDF content"


async def test_retrieval_finds_refund_section(
    seeded_kb: dict[str, Any], session_factory: Any
) -> None:
    async with session_factory() as session:
        retriever = Retriever(session)
        results = await retriever.retrieve(
            tenant_id=seeded_kb["tenant_id"],
            query="How long do refunds take?",
            collection_id=seeded_kb["collection_id"],
        )
        assert results
        top = await Reranker().rerank("How long do refunds take?", results, top_k=3)
        assert "refund" in top[0].chunk.content.lower()


async def test_retrieval_tenant_isolation(seeded_kb: dict[str, Any], session_factory: Any) -> None:
    """Another tenant gets zero chunks — isolation is unconditional."""
    async with session_factory() as session:
        retriever = Retriever(session)
        results = await retriever.retrieve(
            tenant_id=uuid.uuid4(),
            query="refund policy",
            collection_id=seeded_kb["collection_id"],
        )
        assert results == []


async def test_policy_agent_grounded_answer_with_citations(
    seeded_kb: dict[str, Any], session_factory: Any
) -> None:
    """Policy agent retrieves context and produces a cited answer."""

    from app.ai.agents import PolicyAgent
    from app.ai.agents.base_agent import AgentDeps
    from app.ai.context.context_manager import ContextManager
    from app.ai.tools.registry import build_default_registry

    class FakeLLM:
        async def available(self, tenant_id: object, purpose: str) -> bool:
            return True

        async def complete(
            self,
            messages: list[dict[str, str]],
            tenant_id: object,
            purpose: str = "conversation",
            **kwargs: object,
        ) -> Any:
            class R:
                content = (
                    "Refunds are processed within 5-7 business days after we receive the item."
                )
                tokens_in = 10
                tokens_out = 5

            return R()

    async with session_factory() as session, session.begin():
        deps = AgentDeps(
            db=session,
            llm=FakeLLM(),
            tools=build_default_registry(),
            context=ContextManager(session),
            tenant_id=seeded_kb["tenant_id"],
            conversation_id=uuid.uuid4(),
        )
        state = {"message": "How long do refunds take?", "history": []}
        result = await PolicyAgent().run(deps, state)
        assert result["agent_key"] == "policy_agent"
        assert result["degraded_reason"] is None
        assert result["citations"], "citations required for grounded answers"
        assert "5-7 business days" in result["response"]


async def test_kb_retrieve_tool_degrades_without_collection(session_factory: Any) -> None:
    """No collection configured → structured configuration error."""
    from app.ai.tools.base_tool import ToolContext
    from app.ai.tools.registry import build_default_registry

    async with session_factory() as session, session.begin():
        registry = build_default_registry()
        ctx = ToolContext(
            db=session,
            tenant_id=uuid.uuid4(),
            conversation_id=None,
            allowed_tools={"kb_retrieve"},
        )
        result = await registry.execute("kb_retrieve", ctx, {"query": "refund policy"})
        assert not result.ok
        assert result.error_code == "configuration_error"
