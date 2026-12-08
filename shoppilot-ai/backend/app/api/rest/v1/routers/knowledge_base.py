"""Knowledge-base management endpoints (tenant-scoped)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi import Response as FastAPIResponse
from sqlalchemy import func, select

from app.ai.rag.pipelines import IngestionService
from app.ai.rag.reranking import Reranker
from app.ai.rag.retrieval import Retriever
from app.api.dependencies import DbDep, PrincipalDep, require_permission
from app.core.exceptions import AuthorizationError, NotFoundError, ValidationFailedError
from app.core.rbac import PermissionCode
from database.models import Document, KnowledgeCollection

router = APIRouter(prefix="/knowledge-base", tags=["Knowledge Base"])

kb_write = require_permission(PermissionCode.KNOWLEDGE_WRITE)
kb_read = require_permission(PermissionCode.KNOWLEDGE_READ)

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB


def _assert_collection_access(principal: PrincipalDep, collection: KnowledgeCollection) -> None:
    """Cross-tenant collection access is refused."""
    if principal.is_platform_admin:
        return
    if principal.tenant_id != collection.tenant_id:
        raise AuthorizationError("Collection belongs to a different tenant.")


@router.post("/collections", status_code=201, dependencies=[Depends(kb_write)])
async def create_collection(
    payload: dict[str, object], principal: PrincipalDep, db: DbDep
) -> dict[str, object]:
    """Create a knowledge collection."""
    from app.api.rest.v1.schemas_kb import CollectionIn, CollectionOut

    if principal.tenant_id is None:
        raise AuthorizationError("Platform admins must operate within a tenant context.")
    data = CollectionIn.model_validate(payload)
    if data.chunk_overlap >= data.chunk_size:
        raise ValidationFailedError("chunk_overlap must be smaller than chunk_size.")
    collection = KnowledgeCollection(
        tenant_id=principal.tenant_id,
        name=data.name,
        description=data.description,
        chunk_size=data.chunk_size,
        chunk_overlap=data.chunk_overlap,
        top_k=data.top_k,
        similarity_threshold=data.similarity_threshold,
    )
    db.add(collection)
    await db.flush()
    return CollectionOut(
        id=collection.id,
        tenant_id=collection.tenant_id,
        name=collection.name,
        description=collection.description,
        chunk_size=collection.chunk_size,
        chunk_overlap=collection.chunk_overlap,
        top_k=collection.top_k,
        similarity_threshold=collection.similarity_threshold,
        is_active=collection.is_active,
        document_count=0,
        created_at=collection.created_at,
    ).model_dump()


@router.get("/collections", dependencies=[Depends(kb_read)])
async def list_collections(principal: PrincipalDep, db: DbDep) -> dict[str, object]:
    """List the tenant's collections with document counts."""
    from app.api.rest.v1.schemas_kb import CollectionOut

    if principal.tenant_id is None:
        raise AuthorizationError("Platform admins must operate within a tenant context.")
    rows = (
        (
            await db.execute(
                select(KnowledgeCollection)
                .where(
                    KnowledgeCollection.tenant_id == principal.tenant_id,
                    KnowledgeCollection.deleted_at.is_(None),
                )
                .order_by(KnowledgeCollection.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    count_rows = (
        await db.execute(
            select(Document.collection_id, func.count())
            .where(Document.deleted_at.is_(None))
            .group_by(Document.collection_id)
        )
    ).all()
    counts: dict[uuid.UUID, int] = {cid: int(cnt) for cid, cnt in count_rows}
    items = [
        CollectionOut(
            id=c.id,
            tenant_id=c.tenant_id,
            name=c.name,
            description=c.description,
            chunk_size=c.chunk_size,
            chunk_overlap=c.chunk_overlap,
            top_k=c.top_k,
            similarity_threshold=c.similarity_threshold,
            is_active=c.is_active,
            document_count=int(counts.get(c.id, 0)),
            created_at=c.created_at,
        ).model_dump()
        for c in rows
    ]
    return {"items": items, "total": len(items)}


@router.get("/collections/{collection_id}", dependencies=[Depends(kb_read)])
async def get_collection(
    collection_id: uuid.UUID, principal: PrincipalDep, db: DbDep
) -> dict[str, object]:
    """Get a collection (tenant ownership enforced)."""
    from app.api.rest.v1.schemas_kb import CollectionOut

    collection = await db.get(KnowledgeCollection, collection_id)
    if collection is None or collection.deleted_at is not None:
        raise NotFoundError("Collection not found.")
    _assert_collection_access(principal, collection)
    doc_count = int(
        (
            await db.execute(
                select(func.count())
                .select_from(Document)
                .where(
                    Document.collection_id == collection_id,
                    Document.deleted_at.is_(None),
                )
            )
        ).scalar_one()
    )
    return CollectionOut(
        id=collection.id,
        tenant_id=collection.tenant_id,
        name=collection.name,
        description=collection.description,
        chunk_size=collection.chunk_size,
        chunk_overlap=collection.chunk_overlap,
        top_k=collection.top_k,
        similarity_threshold=collection.similarity_threshold,
        is_active=collection.is_active,
        document_count=doc_count,
        created_at=collection.created_at,
    ).model_dump()


@router.delete("/collections/{collection_id}", status_code=204, dependencies=[Depends(kb_write)])
async def delete_collection(
    collection_id: uuid.UUID, principal: PrincipalDep, db: DbDep
) -> FastAPIResponse:
    """Soft-delete a collection."""
    collection = await db.get(KnowledgeCollection, collection_id)
    if collection is None:
        raise NotFoundError("Collection not found.")
    _assert_collection_access(principal, collection)
    from datetime import UTC, datetime

    collection.deleted_at = datetime.now(UTC)
    collection.is_active = False
    await db.flush()
    return FastAPIResponse(status_code=204)


@router.post(
    "/collections/{collection_id}/documents", status_code=201, dependencies=[Depends(kb_write)]
)
async def upload_document(
    collection_id: uuid.UUID,
    principal: PrincipalDep,
    db: DbDep,
    file: UploadFile = File(...),  # noqa: B008
    ingest: bool = Query(default=True),
) -> dict[str, object]:
    """Upload a document (PDF/DOCX/TXT/MD) and trigger ingestion."""
    from app.api.rest.v1.schemas_kb import DocumentOut

    collection = await db.get(KnowledgeCollection, collection_id)
    if collection is None or collection.deleted_at is not None:
        raise NotFoundError("Collection not found.")
    _assert_collection_access(principal, collection)

    payload = await file.read()
    if len(payload) > MAX_UPLOAD_BYTES:
        raise ValidationFailedError("File exceeds the 10 MB upload limit.")
    filename = file.filename or "document.txt"
    mime = file.content_type or "text/plain"
    if not any(
        s in (mime + filename.lower())
        for s in ("pdf", "docx", "wordprocessingml", "text", "markdown", "txt", "md")
    ):
        raise ValidationFailedError("Unsupported file type. Use PDF, DOCX, TXT or Markdown.")

    document = Document(
        collection_id=collection_id,
        title=filename,
        mime_type=mime,
        size_bytes=len(payload),
        ingestion_status="pending",
        uploaded_by=principal.user_id,
        metadata_json={
            "raw_content": payload.decode("utf-8", errors="replace")
            if not (
                mime.endswith("pdf")
                or filename.lower().endswith(".pdf")
                or "wordprocessingml" in mime
                or filename.lower().endswith(".docx")
            )
            else None
        },
    )
    # Binary formats: keep bytes in a column-free path is impossible — store base64-ish text
    if document.metadata_json.get("raw_content") is None:
        import base64

        document.metadata_json = {
            "raw_content": base64.b64encode(payload).decode(),
            "binary": True,
        }
    db.add(document)
    await db.flush()

    status = "pending"
    detail = "Queued for ingestion."
    if ingest:
        document = await IngestionService(db).ingest_document(document.id)
        status = document.ingestion_status or "pending"
        detail = (
            "Ingested inline."
            if status == "completed"
            else (document.ingestion_error or "Ingestion failed.")
        )

    return DocumentOut(
        id=document.id,
        collection_id=document.collection_id,
        title=document.title,
        mime_type=document.mime_type,
        size_bytes=document.size_bytes,
        ingestion_status=document.ingestion_status or "pending",
        ingestion_error=document.ingestion_error,
        chunk_count=document.chunk_count,
        created_at=document.created_at,
    ).model_dump() | {"detail": detail}


@router.get("/collections/{collection_id}/documents", dependencies=[Depends(kb_read)])
async def list_documents(
    collection_id: uuid.UUID,
    principal: PrincipalDep,
    db: DbDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> dict[str, object]:
    """List documents of a collection."""
    from app.api.rest.v1.schemas_kb import DocumentOut

    collection = await db.get(KnowledgeCollection, collection_id)
    if collection is None:
        raise NotFoundError("Collection not found.")
    _assert_collection_access(principal, collection)
    total = int(
        (
            await db.execute(
                select(func.count())
                .select_from(Document)
                .where(
                    Document.collection_id == collection_id,
                    Document.deleted_at.is_(None),
                )
            )
        ).scalar_one()
    )
    rows = (
        (
            await db.execute(
                select(Document)
                .where(
                    Document.collection_id == collection_id,
                    Document.deleted_at.is_(None),
                )
                .order_by(Document.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return {
        "items": [
            DocumentOut(
                id=d.id,
                collection_id=d.collection_id,
                title=d.title,
                mime_type=d.mime_type,
                size_bytes=d.size_bytes,
                ingestion_status=d.ingestion_status or "pending",
                ingestion_error=d.ingestion_error,
                chunk_count=d.chunk_count,
                created_at=d.created_at,
            ).model_dump()
            for d in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/documents/{document_id}", dependencies=[Depends(kb_read)])
async def get_document(
    document_id: uuid.UUID, principal: PrincipalDep, db: DbDep
) -> dict[str, object]:
    """Document metadata + ingestion status."""
    from app.api.rest.v1.schemas_kb import DocumentOut

    document = await db.get(Document, document_id)
    if document is None or document.deleted_at is not None:
        raise NotFoundError("Document not found.")
    collection = await db.get(KnowledgeCollection, document.collection_id)
    if collection is not None:
        _assert_collection_access(principal, collection)
    return DocumentOut(
        id=document.id,
        collection_id=document.collection_id,
        title=document.title,
        mime_type=document.mime_type,
        size_bytes=document.size_bytes,
        ingestion_status=document.ingestion_status or "pending",
        ingestion_error=document.ingestion_error,
        chunk_count=document.chunk_count,
        created_at=document.created_at,
    ).model_dump()


@router.post("/documents/{document_id}/ingest", dependencies=[Depends(kb_write)])
async def trigger_ingestion(
    document_id: uuid.UUID, principal: PrincipalDep, db: DbDep
) -> dict[str, object]:
    """(Re-)ingest a document."""
    from app.api.rest.v1.schemas_kb import IngestionTriggerOut

    document = await db.get(Document, document_id)
    if document is None or document.deleted_at is not None:
        raise NotFoundError("Document not found.")
    collection = await db.get(KnowledgeCollection, document.collection_id)
    if collection is not None:
        _assert_collection_access(principal, collection)
    document = await IngestionService(db).ingest_document(document_id)
    return IngestionTriggerOut(
        document_id=document.id,
        status=document.ingestion_status or "pending",
        detail="Completed."
        if document.ingestion_status == "completed"
        else (document.ingestion_error or ""),
    ).model_dump()


@router.delete("/documents/{document_id}", status_code=204, dependencies=[Depends(kb_write)])
async def delete_document(
    document_id: uuid.UUID, principal: PrincipalDep, db: DbDep
) -> FastAPIResponse:
    """Soft-delete a document."""
    from datetime import UTC, datetime

    document = await db.get(Document, document_id)
    if document is None:
        raise NotFoundError("Document not found.")
    collection = await db.get(KnowledgeCollection, document.collection_id)
    if collection is not None:
        _assert_collection_access(principal, collection)
    document.deleted_at = datetime.now(UTC)
    await db.flush()
    return FastAPIResponse(status_code=204)


@router.post("/retrieval-test", dependencies=[Depends(kb_read)])
async def retrieval_test(
    payload: dict[str, object], principal: PrincipalDep, db: DbDep
) -> dict[str, object]:
    """Test retrieval: query → retrieved chunks with relevance scores."""
    from app.api.rest.v1.schemas_kb import RetrievalTestOut, RetrievedChunkOut

    if principal.tenant_id is None:
        raise AuthorizationError("Platform admins must operate within a tenant context.")
    from app.api.rest.v1.schemas_kb import RetrievalTestRequest

    data = RetrievalTestRequest.model_validate(payload)
    retriever = Retriever(db)
    results = await retriever.retrieve(
        tenant_id=principal.tenant_id,
        query=data.query,
        collection_id=data.collection_id,
        top_k=data.top_k or 5,
    )
    reranked = await Reranker().rerank(data.query, results, top_k=data.top_k or 5)
    chunk_items = [
        RetrievedChunkOut(
            chunk_id=c.chunk.id,
            document_id=c.chunk.document_id,
            document_title=c.document_title,
            chunk_index=c.chunk.chunk_index,
            content=c.chunk.content[:600],
            score=round(c.rerank_score or c.fusion_score, 4),
        )
        for c in reranked
    ]
    return RetrievalTestOut(
        query=data.query, collection_id=data.collection_id, chunks=chunk_items
    ).model_dump()
