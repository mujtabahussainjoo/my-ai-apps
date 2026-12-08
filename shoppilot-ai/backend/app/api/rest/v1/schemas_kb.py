"""Knowledge-base request/response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class CollectionIn(BaseModel):
    """Collection creation payload."""

    name: str = Field(min_length=1)
    description: str | None = None
    chunk_size: int = Field(default=1000, ge=100, le=4000)
    chunk_overlap: int = Field(default=200, ge=0, le=1000)
    top_k: int = Field(default=5, ge=1, le=20)
    similarity_threshold: float = Field(default=0.75, ge=0.0, le=1.0)


class CollectionOut(BaseModel):
    """Collection representation."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    description: str | None
    chunk_size: int
    chunk_overlap: int
    top_k: int
    similarity_threshold: float
    is_active: bool
    document_count: int = 0
    created_at: datetime


class DocumentOut(BaseModel):
    """Document representation."""

    id: uuid.UUID
    collection_id: uuid.UUID
    title: str
    mime_type: str | None
    size_bytes: int | None
    ingestion_status: str
    ingestion_error: str | None
    chunk_count: int | None
    created_at: datetime


class RetrievalTestRequest(BaseModel):
    """Retrieval-test payload (dashboard 'test retrieval' feature)."""

    query: str = Field(min_length=2, max_length=500)
    collection_id: uuid.UUID | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)


class RetrievedChunkOut(BaseModel):
    """One retrieved chunk with its scores."""

    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    chunk_index: int
    content: str
    score: float


class RetrievalTestOut(BaseModel):
    """Retrieval-test response."""

    query: str
    chunks: list[RetrievedChunkOut]
    collection_id: uuid.UUID | None = None


class IngestionTriggerOut(BaseModel):
    """Response for the ingest trigger endpoint."""

    document_id: uuid.UUID
    status: str
    detail: str
