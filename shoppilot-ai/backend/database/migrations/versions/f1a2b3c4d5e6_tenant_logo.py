"""tenant logo

Revision ID: f1a2b3c4d5e6
Revises: f7a8b9c0d1e2
Create Date: 2026-12-08 10:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f1a2b3c4d5e6"
down_revision: str | None = "f7a8b9c0d1e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add tenant branding column for the uploaded logo path."""
    op.add_column("tenants", sa.Column("logo_path", sa.String(length=512), nullable=True))


def downgrade() -> None:
    op.drop_column("tenants", "logo_path")
