"""autonomous agent: state, reviews, strategy params, optimizations, trailing stop

Revision ID: d5e7f9a1c3b5
Revises: c9d4e6f8a1b3
Create Date: 2026-12-26

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d5e7f9a1c3b5"
down_revision: Union[str, None] = "c9d4e6f8a1b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("risk_settings", sa.Column("trailing_stop_pct", sa.Numeric(6, 2), nullable=True, server_default="2"))
    op.create_table(
        "agent_state",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), unique=True, nullable=False),
        sa.Column("state", sa.String(12), nullable=False, server_default="running"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "trade_reviews",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("trade_id", sa.Uuid(), sa.ForeignKey("demo_trades.id"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("symbol", sa.String(40), nullable=False),
        sa.Column("taken_by", sa.String(8), server_default="agent"),
        sa.Column("net_pnl", sa.Numeric(30, 10), nullable=False),
        sa.Column("win", sa.Boolean(), nullable=False),
        sa.Column("entry_trend", sa.String(16), nullable=True),
        sa.Column("exit_reason", sa.String(20), nullable=False),
        sa.Column("planned_take_profit", sa.Numeric(30, 10), nullable=True),
        sa.Column("planned_stop_loss", sa.Numeric(30, 10), nullable=True),
        sa.Column("expected_rr", sa.Numeric(10, 3), nullable=True),
        sa.Column("lesson", sa.Text(), nullable=False),
        sa.Column("holding_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_trade_reviews_user_id", "trade_reviews", ["user_id"])
    op.create_index("ix_trade_reviews_trade_id", "trade_reviews", ["trade_id"])
    op.create_table(
        "strategy_params",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), unique=True, nullable=False),
        sa.Column("min_confidence_trade", sa.Numeric(6, 2), nullable=False, server_default="60"),
        sa.Column("min_risk_reward_ratio", sa.Numeric(6, 3), nullable=False, server_default="1.5"),
        sa.Column("trailing_stop_pct", sa.Numeric(6, 2), nullable=False, server_default="2"),
        sa.Column("risk_per_trade_pct", sa.Numeric(8, 4), nullable=False, server_default="0.5"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "strategy_optimizations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("applied", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("proposed_params", sa.JSON(), nullable=False),
        sa.Column("baseline_metrics", sa.JSON(), nullable=False),
        sa.Column("candidate_metrics", sa.JSON(), nullable=False),
        sa.Column("oos_baseline", sa.JSON(), nullable=True),
        sa.Column("oos_candidate", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("strategy_optimizations")
    op.drop_table("strategy_params")
    op.drop_index("ix_trade_reviews_trade_id", table_name="trade_reviews")
    op.drop_index("ix_trade_reviews_user_id", table_name="trade_reviews")
    op.drop_table("trade_reviews")
    op.drop_table("agent_state")
    op.drop_column("risk_settings", "trailing_stop_pct")
