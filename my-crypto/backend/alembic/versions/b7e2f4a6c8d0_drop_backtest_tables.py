"""drop backtest tables

Revision ID: b7e2f4a6c8d0
Revises: a3f8c1d2e4b6
Create Date: 2026-12-26

"""
from typing import Sequence, Union

from alembic import op

revision: str = "b7e2f4a6c8d0"
down_revision: Union[str, None] = "a3f8c1d2e4b6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("DROP TABLE IF EXISTS backtest_results")
    op.execute("DROP TABLE IF EXISTS backtest_runs")


def downgrade() -> None:
    pass
