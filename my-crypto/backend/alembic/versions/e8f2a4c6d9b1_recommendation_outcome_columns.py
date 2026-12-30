"""recommendation outcome columns

Revision ID: e8f2a4c6d9b1
Revises: d5e7f9a1c3b5
Create Date: 2026-12-27

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e8f2a4c6d9b1"
down_revision: Union[str, None] = "d5e7f9a1c3b5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("trade_recommendations", sa.Column("outcome", sa.String(16), nullable=True))
    op.add_column("trade_recommendations", sa.Column("outcome_at", sa.DateTime(), nullable=True))
    op.add_column(
        "trade_recommendations",
        sa.Column("outcome_r_multiple", sa.Numeric(10, 4), nullable=True),
    )
    op.create_index(
        op.f("ix_trade_recommendations_outcome"),
        "trade_recommendations",
        ["outcome"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_trade_recommendations_outcome"), table_name="trade_recommendations")
    op.drop_column("trade_recommendations", "outcome_r_multiple")
    op.drop_column("trade_recommendations", "outcome_at")
    op.drop_column("trade_recommendations", "outcome")
