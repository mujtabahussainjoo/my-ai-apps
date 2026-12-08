"""widget public key

Revision ID: b82294d9da3d
Revises: a1b2c3d4e5f6
Create Date: 2026-12-05 14:45:20.102706

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b82294d9da3d"
down_revision: str | None = "a1b2c3d4e5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Widget keys on stores; restore the pgvector column the broken revision dropped."""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS embedding vector")
    op.add_column("stores", sa.Column("widget_public_key", sa.String(length=64), nullable=True))
    op.create_index(
        op.f("ix_stores_widget_public_key"), "stores", ["widget_public_key"], unique=True
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_stores_widget_public_key"), table_name="stores")
    op.drop_column("stores", "widget_public_key")
