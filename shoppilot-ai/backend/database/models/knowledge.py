"""Knowledge-base, evaluation and observability models."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.base import Base, TimestampMixin, UUIDPkMixin


class KnowledgeCollection(Base, UUIDPkMixin, TimestampMixin):
    """A named collection of knowledge documents owned by a tenant."""

    __tablename__ = "knowledge_collections"

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    chunk_size: Mapped[int] = mapped_column(Integer, default=1000)
    chunk_overlap: Mapped[int] = mapped_column(Integer, default=200)
    top_k: Mapped[int] = mapped_column(Integer, default=5)
    similarity_threshold: Mapped[float] = mapped_column(Float, default=0.75)
    embedding_model_config_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("model_configs.id")
    )
    reranking_model_config_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("model_configs.id")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    documents: Mapped[list[Document]] = relationship(
        back_populates="collection", cascade="all, delete-orphan"
    )


class Document(Base, UUIDPkMixin, TimestampMixin):
    """An ingested document (PDF/DOCX/TXT/MD)."""

    __tablename__ = "documents"
    __table_args__ = (Index("ix_documents_collection_status", "collection_id", "ingestion_status"),)

    collection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("knowledge_collections.id"), index=True
    )
    title: Mapped[str] = mapped_column(String(512))
    source_uri: Mapped[str | None] = mapped_column(String(1024))
    mime_type: Mapped[str | None] = mapped_column(String(128))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    ingestion_status: Mapped[str] = mapped_column(
        String(16), default="pending", index=True
    )  # pending|processing|completed|failed
    ingestion_error: Mapped[str | None] = mapped_column(Text)
    chunk_count: Mapped[int | None] = mapped_column(Integer)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    collection: Mapped[KnowledgeCollection] = relationship(back_populates="documents")


class DocumentChunk(Base, UUIDPkMixin, TimestampMixin):
    """A chunk of a document. Vector column lands with pgvector in Phase 5."""

    __tablename__ = "document_chunks"
    __table_args__ = (Index("ix_chunks_document_index", "document_id", "chunk_index"),)

    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id"), index=True)
    chunk_index: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    token_count: Mapped[int | None] = mapped_column(Integer)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class EvaluationDataset(Base, UUIDPkMixin, TimestampMixin):
    """A versioned evaluation dataset (YAML ingested or dashboard-managed)."""

    __tablename__ = "evaluation_datasets"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    category: Mapped[str] = mapped_column(String(32), index=True)  # rag|llm|agents|security
    version: Mapped[int] = mapped_column(Integer, default=1)
    cases: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class EvaluationRun(Base, UUIDPkMixin, TimestampMixin):
    """One execution of a dataset against configured models/agents/prompts."""

    __tablename__ = "evaluation_runs"

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tenants.id"), index=True)
    dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_datasets.id"), index=True)
    status: Mapped[str] = mapped_column(
        String(16), default="pending"
    )  # pending|running|completed|failed
    configuration: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    triggered_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class EvaluationResult(Base, UUIDPkMixin, TimestampMixin):
    """Metric results for an evaluation run (one row per metric)."""

    __tablename__ = "evaluation_results"
    __table_args__ = (Index("ix_results_run_metric", "run_id", "metric"),)

    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id"), index=True)
    case_id: Mapped[str | None] = mapped_column(String(64))
    metric: Mapped[str] = mapped_column(String(64))
    score: Mapped[float | None] = mapped_column(Float)
    passed: Mapped[bool | None] = mapped_column(Boolean)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class ApplicationLog(Base, UUIDPkMixin, TimestampMixin):
    """Structured application/event logs browsable in the dashboard."""

    __tablename__ = "application_logs"
    __table_args__ = (
        Index("ix_applogs_tenant_created", "tenant_id", "created_at"),
        Index("ix_applogs_severity_created", "severity", "created_at"),
    )

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tenants.id"), index=True)
    correlation_id: Mapped[str | None] = mapped_column(String(64), index=True)
    category: Mapped[str] = mapped_column(
        String(32), index=True
    )  # api|llm|agent|tool|guardrail|error
    severity: Mapped[str] = mapped_column(String(16))  # debug|info|warning|error
    message: Mapped[str] = mapped_column(Text)
    context: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class AuditLog(Base, UUIDPkMixin, TimestampMixin):
    """Immutable audit trail for configuration and authorization changes."""

    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_tenant_created", "tenant_id", "created_at"),)

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tenants.id"), index=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(128))
    resource_type: Mapped[str] = mapped_column(String(64))
    resource_id: Mapped[str | None] = mapped_column(String(64))
    before_state: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    after_state: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    correlation_id: Mapped[str | None] = mapped_column(String(64))
