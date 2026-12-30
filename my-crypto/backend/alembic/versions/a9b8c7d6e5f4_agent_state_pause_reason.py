"""agent_state: pause reason + resume timestamp (kill-switch counters reset on resume)

Revision ID: a9b8c7d6e5f4
Revises: b1c2d3e4f5a7
Create Date: 2026-12-30

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a9b8c7d6e5f4"
down_revision: Union[str, None] = "b1c2d3e4f5a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("agent_state", sa.Column("paused_reason", sa.Text(), nullable=True))
    op.add_column("agent_state", sa.Column("resumed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("agent_state", "resumed_at")
    op.drop_column("agent_state", "paused_reason")
