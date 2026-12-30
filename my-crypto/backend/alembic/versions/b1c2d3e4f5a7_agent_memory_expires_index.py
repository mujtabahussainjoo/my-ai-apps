"""self-evolution: agent_memory expires_at index

Revision ID: b1c2d3e4f5a7
Revises: a5b6c7d8e9f0
Create Date: 2026-12-29

"""
from typing import Sequence, Union

from alembic import op

revision: str = "b1c2d3e4f5a7"
down_revision: Union[str, None] = "a5b6c7d8e9f0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index("ix_agent_memory_expires_at", "agent_memory", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_agent_memory_expires_at", table_name="agent_memory")
