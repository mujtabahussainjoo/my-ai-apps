"""demo trading: taken_by tag and account.auto_trade

Revision ID: c9d4e6f8a1b3
Revises: b7e2f4a6c8d0
Create Date: 2026-12-26

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c9d4e6f8a1b3"
down_revision: Union[str, None] = "b7e2f4a6c8d0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("accounts", sa.Column("auto_trade", sa.Boolean(), nullable=True, server_default=sa.text("false")))
    for table in ("demo_orders", "demo_positions", "demo_trades"):
        op.add_column(table, sa.Column("taken_by", sa.String(8), nullable=True, server_default="manual"))


def downgrade() -> None:
    for table in ("demo_orders", "demo_positions", "demo_trades"):
        op.drop_column(table, "taken_by")
    op.drop_column("accounts", "auto_trade")
