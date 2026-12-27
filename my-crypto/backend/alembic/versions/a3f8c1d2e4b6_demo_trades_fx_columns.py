"""demo_trades: fx_rate_usd_inr and net_pnl_inr

Revision ID: a3f8c1d2e4b6
Revises: 1711b0459ba4
Create Date: 2026-12-26

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a3f8c1d2e4b6"
down_revision: Union[str, None] = "1711b0459ba4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "demo_trades",
        sa.Column("fx_rate_usd_inr", sa.Numeric(12, 4), nullable=True),
    )
    op.add_column(
        "demo_trades",
        sa.Column("net_pnl_inr", sa.Numeric(30, 10), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("demo_trades", "net_pnl_inr")
    op.drop_column("demo_trades", "fx_rate_usd_inr")
