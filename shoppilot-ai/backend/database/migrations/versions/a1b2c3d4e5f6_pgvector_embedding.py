"""pgvector embedding column for document_chunks.

Revision ID: a1b2c3d4e5f6
Revises: 08e998bf0e7f
Create Date: 2026-12-05

"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: str | None = "08e998bf0e7f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the (dimension-free) vector column; untyped so any embedding model fits."""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS embedding vector")


def downgrade() -> None:
    """Drop the vector column (JSON embeddings remain)."""
    op.execute("ALTER TABLE document_chunks DROP COLUMN IF EXISTS embedding")
