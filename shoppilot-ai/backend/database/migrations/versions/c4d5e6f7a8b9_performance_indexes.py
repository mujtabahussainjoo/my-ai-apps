"""performance indexes for hot query paths

Revision ID: c4d5e6f7a8b9
Revises: b82294d9da3d
Create Date: 2026-12-06 06:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "c4d5e6f7a8b9"
down_revision: str | None = "b82294d9da3d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Hot paths (per §16 database optimization):
# - open conversation lookup: (tenant_id, session_id, status) — every chat turn
# - message history: conversation_id + created_at — context assembly
# - tool-execution audit browsing: (conversation_id, created_at), (status, created_at)
# - tenant-scoped evaluation lookups: runs by dataset, results by run
# - lexical RAG fallback: trigram-free prefix is unnecessary; document listing
#   by collection + status covers ingestion status polling.

INDEXES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "ix_conversations_tenant_session_status",
        "conversations",
        ("tenant_id", "session_id", "status"),
    ),
    (
        "ix_conversation_messages_conversation_created",
        "conversation_messages",
        ("conversation_id", "created_at"),
    ),
    (
        "ix_tool_executions_conversation_created",
        "tool_executions",
        ("conversation_id", "created_at"),
    ),
    (
        "ix_tool_executions_status_created",
        "tool_executions",
        ("status", "created_at"),
    ),
    (
        "ix_evaluation_runs_dataset_created",
        "evaluation_runs",
        ("dataset_id", "created_at"),
    ),
    (
        "ix_documents_collection_status",
        "documents",
        ("collection_id", "ingestion_status"),
    ),
)


def upgrade() -> None:
    """Create the performance indexes (idempotent IF NOT EXISTS)."""
    for name, table, columns in INDEXES:
        op.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({', '.join(columns)})")


def downgrade() -> None:
    """Drop the performance indexes."""
    for name, _table, _columns in reversed(INDEXES):
        op.execute(f"DROP INDEX IF EXISTS {name}")
