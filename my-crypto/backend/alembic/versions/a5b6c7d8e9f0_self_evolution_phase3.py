"""self-evolution phase 3: rubric_profiles table

Revision ID: a5b6c7d8e9f0
Revises: f1a2b3c4d5e6
Create Date: 2026-12-29

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a5b6c7d8e9f0"
down_revision: Union[str, None] = "f1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "rubric_profiles",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("rule_params", postgresql.JSONB().with_variant(sa.JSON(), "sqlite"), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1"),
        sa.Column("active", sa.Boolean(), server_default=sa.text("false")),
        sa.Column("source_run_id", sa.Uuid(), sa.ForeignKey("agent_runs.id"), nullable=True),
        sa.Column("adopted_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_rubric_profiles_user_id", "rubric_profiles", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_rubric_profiles_user_id", table_name="rubric_profiles")
    op.drop_table("rubric_profiles")
