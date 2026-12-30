import enum
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy import ForeignKey, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

JSONType = JSONB().with_variant(sa.JSON(), "sqlite")
Money = Numeric(30, 10)


class AccountType(str, enum.Enum):
    demo = "demo"
    live = "live"


class OrderSide(str, enum.Enum):
    buy = "buy"
    sell = "sell"


class OrderType(str, enum.Enum):
    market = "market"
    limit = "limit"


class OrderStatus(str, enum.Enum):
    pending = "pending"
    open = "open"
    partially_filled = "partially_filled"
    filled = "filled"
    cancelled = "cancelled"
    rejected = "rejected"


class PositionStatus(str, enum.Enum):
    open = "open"
    closed = "closed"


class RecommendationAction(str, enum.Enum):
    strong_buy = "STRONG_BUY"
    buy = "BUY"
    wait = "WAIT"
    hold = "HOLD"
    avoid = "AVOID"
    exit = "EXIT"


class RecommendationStatus(str, enum.Enum):
    active = "active"
    executed = "executed"
    rejected = "rejected"
    expired = "expired"
    cancelled = "cancelled"


class RunStatus(str, enum.Enum):
    running = "running"
    completed = "completed"
    failed = "failed"


class ExitReason(str, enum.Enum):
    stop_loss = "stop_loss"
    take_profit = "take_profit"
    manual = "manual"
    signal_exit = "signal_exit"


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(sa.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _timestamps() -> tuple:
    return (
        mapped_column(sa.DateTime(timezone=True), server_default=func.now(), nullable=False),
        mapped_column(
            sa.DateTime(timezone=True),
            server_default=func.now(),
            onupdate=func.now(),
            nullable=False,
        ),
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = _uuid_pk()
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(128))
    display_name: Mapped[str | None] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(default=True)
    is_superuser: Mapped[bool] = mapped_column(default=False)
    created_at, updated_at = _timestamps()

    accounts = relationship("Account", back_populates="user", cascade="all, delete-orphan")


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (UniqueConstraint("user_id", "account_type"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    account_type: Mapped[AccountType] = mapped_column(
        sa.Enum(AccountType, native_enum=False, length=16), index=True
    )
    base_currency: Mapped[str] = mapped_column(String(16), default="USDT")
    initial_balance: Mapped[Decimal] = mapped_column(Money)
    current_balance: Mapped[Decimal] = mapped_column(Money)
    locked_balance: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    is_active: Mapped[bool] = mapped_column(default=True)
    trading_enabled: Mapped[bool] = mapped_column(default=False)
    auto_trade: Mapped[bool] = mapped_column(default=False)
    created_at, updated_at = _timestamps()

    user = relationship("User", back_populates="accounts")
    orders = relationship("DemoOrder", back_populates="account")


class ExchangeConnection(Base):
    __tablename__ = "exchange_connections"

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    exchange_id: Mapped[str] = mapped_column(String(32))
    label: Mapped[str] = mapped_column(String(100))
    api_key_encrypted: Mapped[str] = mapped_column(Text)
    api_secret_encrypted: Mapped[str] = mapped_column(Text)
    passphrase_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    permissions_note: Mapped[str | None] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(default=True)
    status: Mapped[str] = mapped_column(String(32), default="unverified")
    last_checked_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at, updated_at = _timestamps()


class Cryptocurrency(Base):
    __tablename__ = "cryptocurrencies"

    id: Mapped[uuid.UUID] = _uuid_pk()
    coingecko_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    symbol: Mapped[str] = mapped_column(String(20), index=True)
    name: Mapped[str] = mapped_column(String(100))
    image_url: Mapped[str | None] = mapped_column(Text)
    market_cap_rank: Mapped[int | None] = mapped_column(sa.Integer)
    categories: Mapped[list | None] = mapped_column(JSONType)
    is_eligible: Mapped[bool] = mapped_column(default=True)
    excluded_reason: Mapped[str | None] = mapped_column(String(255))
    created_at, updated_at = _timestamps()

    fundamentals = relationship("FundamentalMetric", back_populates="cryptocurrency")


class TradingPair(Base):
    __tablename__ = "trading_pairs"
    __table_args__ = (UniqueConstraint("exchange_id", "symbol"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    exchange_id: Mapped[str] = mapped_column(String(32), index=True)
    symbol: Mapped[str] = mapped_column(String(40), index=True)
    base_symbol: Mapped[str] = mapped_column(String(20))
    quote_symbol: Mapped[str] = mapped_column(String(20))
    cryptocurrency_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("cryptocurrencies.id"), nullable=True
    )
    is_eligible: Mapped[bool] = mapped_column(default=False, index=True)
    is_spot: Mapped[bool] = mapped_column(default=True)
    min_notional: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    tick_size: Mapped[Decimal | None] = mapped_column(Numeric(24, 14), nullable=True)
    step_size: Mapped[Decimal | None] = mapped_column(Numeric(24, 14), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="active")
    last_scanned_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at, updated_at = _timestamps()

    cryptocurrency = relationship("Cryptocurrency")


class MarketCandle(Base):
    __tablename__ = "market_candles"

    trading_pair_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("trading_pairs.id"), primary_key=True
    )
    timeframe: Mapped[str] = mapped_column(String(8), primary_key=True)
    open_time: Mapped[datetime] = mapped_column(primary_key=True)
    open: Mapped[Decimal] = mapped_column(Numeric(24, 10))
    high: Mapped[Decimal] = mapped_column(Numeric(24, 10))
    low: Mapped[Decimal] = mapped_column(Numeric(24, 10))
    close: Mapped[Decimal] = mapped_column(Numeric(24, 10))
    volume: Mapped[Decimal] = mapped_column(Numeric(30, 10))
    quote_volume: Mapped[Decimal | None] = mapped_column(Numeric(30, 10), nullable=True)
    trades_count: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    closed: Mapped[bool] = mapped_column(default=True)

    __table_args__ = (sa.Index("ix_candles_pair_tf_time_desc", "trading_pair_id", "timeframe", "open_time"),)


class MarketSnapshot(Base):
    __tablename__ = "market_snapshots"

    id: Mapped[uuid.UUID] = _uuid_pk()
    trading_pair_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trading_pairs.id"), index=True)
    price: Mapped[Decimal] = mapped_column(Money)
    change_pct_1h: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    change_pct_24h: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    volume_24h: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    market_cap: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    volume_to_market_cap: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    spread_bps: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    liquidity_score: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    snapshot_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), index=True)
    raw: Mapped[dict | None] = mapped_column(JSONType)


class TechnicalIndicator(Base):
    __tablename__ = "technical_indicators"
    __table_args__ = (
        UniqueConstraint("trading_pair_id", "timeframe", "computed_at", name="uq_ti_unique"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    trading_pair_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trading_pairs.id"), index=True)
    timeframe: Mapped[str] = mapped_column(String(8), index=True)
    computed_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    rsi_14: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    macd: Mapped[Decimal | None] = mapped_column(Numeric(24, 10))
    macd_signal: Mapped[Decimal | None] = mapped_column(Numeric(24, 10))
    macd_histogram: Mapped[Decimal | None] = mapped_column(Numeric(24, 10))
    ema_9: Mapped[Decimal | None] = mapped_column(Numeric(24, 10))
    ema_21: Mapped[Decimal | None] = mapped_column(Numeric(24, 10))
    ema_50: Mapped[Decimal | None] = mapped_column(Numeric(24, 10))
    ema_200: Mapped[Decimal | None] = mapped_column(Numeric(24, 10))
    sma_50: Mapped[Decimal | None] = mapped_column(Numeric(24, 10))
    sma_200: Mapped[Decimal | None] = mapped_column(Numeric(24, 10))
    bb_upper: Mapped[Decimal | None] = mapped_column(Numeric(24, 10))
    bb_middle: Mapped[Decimal | None] = mapped_column(Numeric(24, 10))
    bb_lower: Mapped[Decimal | None] = mapped_column(Numeric(24, 10))
    atr_14: Mapped[Decimal | None] = mapped_column(Numeric(24, 10))
    vwap: Mapped[Decimal | None] = mapped_column(Numeric(24, 10))
    adx_14: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    obv: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    volume_ma_20: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    analysis: Mapped[dict | None] = mapped_column(JSONType)


class FundamentalMetric(Base):
    __tablename__ = "fundamental_metrics"

    id: Mapped[uuid.UUID] = _uuid_pk()
    cryptocurrency_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("cryptocurrencies.id"), index=True
    )
    source: Mapped[str] = mapped_column(String(64))
    fetched_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    market_cap: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    fully_diluted_valuation: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    circulating_supply: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    total_supply: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    max_supply: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    tvl: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    protocol_revenue_24h: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    github_commits_30d: Mapped[int | None] = mapped_column(sa.Integer)
    holder_concentration: Mapped[Decimal | None] = mapped_column(Numeric(10, 6))
    supply_inflation_pct_annual: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    data: Mapped[dict | None] = mapped_column(JSONType)

    cryptocurrency = relationship("Cryptocurrency", back_populates="fundamentals")


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id: Mapped[uuid.UUID] = _uuid_pk()
    run_type: Mapped[str] = mapped_column(String(32), index=True)
    trigger: Mapped[str] = mapped_column(String(32), default="schedule")
    status: Mapped[RunStatus] = mapped_column(
        sa.Enum(RunStatus, native_enum=False, length=16), default=RunStatus.running, index=True
    )
    started_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(nullable=True)
    summary: Mapped[dict | None] = mapped_column(JSONType)
    error: Mapped[str | None] = mapped_column(Text)


class AgentAnalysis(Base):
    __tablename__ = "agent_analysis"

    id: Mapped[uuid.UUID] = _uuid_pk()
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_runs.id"), index=True)
    agent_name: Mapped[str] = mapped_column(String(64), index=True)
    cryptocurrency_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cryptocurrencies.id"))
    trading_pair_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("trading_pairs.id"))
    timeframe: Mapped[str | None] = mapped_column(String(8))
    verdict: Mapped[str | None] = mapped_column(String(32))
    score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    payload: Mapped[dict | None] = mapped_column(JSONType)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)


class TradeRecommendation(Base):
    __tablename__ = "trade_recommendations"

    id: Mapped[uuid.UUID] = _uuid_pk()
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_runs.id"), nullable=True, index=True
    )
    cryptocurrency_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cryptocurrencies.id"))
    trading_pair_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trading_pairs.id"))
    crypto_name: Mapped[str] = mapped_column(String(100))
    pair_symbol: Mapped[str] = mapped_column(String(40), index=True)
    action: Mapped[RecommendationAction] = mapped_column(
        sa.Enum(RecommendationAction, native_enum=False, length=16), index=True
    )
    status: Mapped[RecommendationStatus] = mapped_column(
        sa.Enum(RecommendationStatus, native_enum=False, length=16),
        default=RecommendationStatus.active,
        index=True,
    )
    __table_args__ = (
        sa.Index("ix_trade_recommendations_created_at", "created_at"),
    )

    current_price: Mapped[Decimal] = mapped_column(Money)
    entry_price: Mapped[Decimal | None] = mapped_column(Money)
    entry_range_low: Mapped[Decimal | None] = mapped_column(Money)
    entry_range_high: Mapped[Decimal | None] = mapped_column(Money)
    stop_loss: Mapped[Decimal | None] = mapped_column(Money)
    target_1: Mapped[Decimal | None] = mapped_column(Money)
    target_2: Mapped[Decimal | None] = mapped_column(Money)
    risk_reward_ratio: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    position_size_quote: Mapped[Decimal | None] = mapped_column(Money)
    position_size_base: Mapped[Decimal | None] = mapped_column(Money)
    estimated_fee: Mapped[Decimal | None] = mapped_column(Money)
    estimated_slippage_bps: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    confidence: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    timeframe: Mapped[str] = mapped_column(String(8))
    expected_holding_period: Mapped[str | None] = mapped_column(String(64))
    technical_explanation: Mapped[str] = mapped_column(Text)
    fundamental_explanation: Mapped[str | None] = mapped_column(Text)
    chart_explanation: Mapped[str | None] = mapped_column(Text)
    sentiment_explanation: Mapped[str | None] = mapped_column(Text)
    risk_assessment: Mapped[str | None] = mapped_column(Text)
    invalidation_conditions: Mapped[list | None] = mapped_column(JSONType)
    data_sources: Mapped[list | None] = mapped_column(JSONType)
    scores: Mapped[dict | None] = mapped_column(JSONType)
    expires_at: Mapped[datetime | None] = mapped_column(nullable=True, index=True)
    outcome: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    outcome_at: Mapped[datetime | None] = mapped_column(nullable=True)
    outcome_r_multiple: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    created_at, updated_at = _timestamps()


class DemoOrder(Base):
    __tablename__ = "demo_orders"

    id: Mapped[uuid.UUID] = _uuid_pk()
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    recommendation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("trade_recommendations.id")
    )
    trading_pair_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trading_pairs.id"))
    symbol: Mapped[str] = mapped_column(String(40), index=True)
    side: Mapped[OrderSide] = mapped_column(sa.Enum(OrderSide, native_enum=False, length=8))
    order_type: Mapped[OrderType] = mapped_column(sa.Enum(OrderType, native_enum=False, length=8))
    status: Mapped[OrderStatus] = mapped_column(
        sa.Enum(OrderStatus, native_enum=False, length=20), index=True
    )
    requested_price: Mapped[Decimal | None] = mapped_column(Money)
    filled_price: Mapped[Decimal | None] = mapped_column(Money)
    quantity_base: Mapped[Decimal] = mapped_column(Money)
    filled_quantity_base: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    quote_amount: Mapped[Decimal | None] = mapped_column(Money)
    fee: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    slippage_bps: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    stop_loss: Mapped[Decimal | None] = mapped_column(Money)
    take_profit: Mapped[Decimal | None] = mapped_column(Money)
    time_in_force: Mapped[str | None] = mapped_column(String(8))
    taken_by: Mapped[str] = mapped_column(String(8), default="manual", server_default="manual", index=True)
    filled_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())

    account = relationship("Account", back_populates="orders")


class DemoPosition(Base):
    __tablename__ = "demo_positions"

    id: Mapped[uuid.UUID] = _uuid_pk()
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    trading_pair_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trading_pairs.id"))
    symbol: Mapped[str] = mapped_column(String(40), index=True)
    status: Mapped[PositionStatus] = mapped_column(
        sa.Enum(PositionStatus, native_enum=False, length=8), default=PositionStatus.open, index=True
    )
    quantity_base: Mapped[Decimal] = mapped_column(Money)
    avg_entry_price: Mapped[Decimal] = mapped_column(Money)
    stop_loss: Mapped[Decimal | None] = mapped_column(Money)
    take_profit: Mapped[Decimal | None] = mapped_column(Money)
    realized_pnl: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    recommendation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("trade_recommendations.id")
    )
    taken_by: Mapped[str] = mapped_column(String(8), default="manual", server_default="manual", index=True)
    opened_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC), index=True
    )
    closed_at: Mapped[datetime | None] = mapped_column(nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )


class DemoTrade(Base):
    __tablename__ = "demo_trades"

    id: Mapped[uuid.UUID] = _uuid_pk()
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    position_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("demo_positions.id"))
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("demo_orders.id"))
    symbol: Mapped[str] = mapped_column(String(40), index=True)
    side: Mapped[OrderSide] = mapped_column(sa.Enum(OrderSide, native_enum=False, length=8))
    entry_price: Mapped[Decimal] = mapped_column(Money)
    exit_price: Mapped[Decimal] = mapped_column(Money)
    quantity_base: Mapped[Decimal] = mapped_column(Money)
    gross_pnl: Mapped[Decimal] = mapped_column(Money)
    fees: Mapped[Decimal] = mapped_column(Money)
    net_pnl: Mapped[Decimal] = mapped_column(Money, index=True)
    pnl_pct: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    exit_reason: Mapped[ExitReason] = mapped_column(
        sa.Enum(ExitReason, native_enum=False, length=20)
    )
    opened_at: Mapped[datetime]
    closed_at: Mapped[datetime] = mapped_column(index=True)
    fx_rate_usd_inr: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    net_pnl_inr: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    taken_by: Mapped[str] = mapped_column(String(8), default="manual", server_default="manual", index=True)


class LiveOrder(Base):
    __tablename__ = "live_orders"

    id: Mapped[uuid.UUID] = _uuid_pk()
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    connection_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("exchange_connections.id"))
    recommendation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("trade_recommendations.id")
    )
    trading_pair_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trading_pairs.id"))
    symbol: Mapped[str] = mapped_column(String(40), index=True)
    side: Mapped[OrderSide] = mapped_column(sa.Enum(OrderSide, native_enum=False, length=8))
    order_type: Mapped[OrderType] = mapped_column(sa.Enum(OrderType, native_enum=False, length=8))
    status: Mapped[OrderStatus] = mapped_column(
        sa.Enum(OrderStatus, native_enum=False, length=20), index=True
    )
    requested_price: Mapped[Decimal | None] = mapped_column(Money)
    filled_price: Mapped[Decimal | None] = mapped_column(Money)
    quantity_base: Mapped[Decimal] = mapped_column(Money)
    filled_quantity_base: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    quote_amount: Mapped[Decimal | None] = mapped_column(Money)
    fee: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    stop_loss: Mapped[Decimal | None] = mapped_column(Money)
    take_profit: Mapped[Decimal | None] = mapped_column(Money)
    exchange_order_id: Mapped[str | None] = mapped_column(String(64), index=True)
    exchange_response: Mapped[dict | None] = mapped_column(JSONType)
    confirmation_token: Mapped[str | None] = mapped_column(String(64))
    confirmed_at: Mapped[datetime | None] = mapped_column(nullable=True)
    filled_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class LiveTrade(Base):
    __tablename__ = "live_trades"

    id: Mapped[uuid.UUID] = _uuid_pk()
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("live_orders.id"))
    position_key: Mapped[str] = mapped_column(String(40), index=True)
    symbol: Mapped[str] = mapped_column(String(40), index=True)
    side: Mapped[OrderSide] = mapped_column(sa.Enum(OrderSide, native_enum=False, length=8))
    entry_price: Mapped[Decimal] = mapped_column(Money)
    exit_price: Mapped[Decimal] = mapped_column(Money)
    quantity_base: Mapped[Decimal] = mapped_column(Money)
    gross_pnl: Mapped[Decimal] = mapped_column(Money)
    fees: Mapped[Decimal] = mapped_column(Money)
    net_pnl: Mapped[Decimal] = mapped_column(Money, index=True)
    pnl_pct: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    tx_hash: Mapped[str | None] = mapped_column(String(80))
    exit_reason: Mapped[ExitReason] = mapped_column(sa.Enum(ExitReason, native_enum=False, length=20))
    opened_at: Mapped[datetime]
    closed_at: Mapped[datetime] = mapped_column(index=True)


class PortfolioSnapshot(Base):
    __tablename__ = "portfolio_snapshots"

    id: Mapped[uuid.UUID] = _uuid_pk()
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    total_value: Mapped[Decimal] = mapped_column(Money)
    cash_balance: Mapped[Decimal] = mapped_column(Money)
    positions_value: Mapped[Decimal] = mapped_column(Money)
    unrealized_pnl: Mapped[Decimal] = mapped_column(Money)
    realized_pnl_cumulative: Mapped[Decimal] = mapped_column(Money)
    daily_pnl: Mapped[Decimal] = mapped_column(Money)
    snapshot_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), index=True)


class RiskSettings(Base):
    __tablename__ = "risk_settings"

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), unique=True)
    risk_per_trade_pct: Mapped[Decimal] = mapped_column(Numeric(8, 4), default=Decimal("0.5"))
    max_open_risk_pct: Mapped[Decimal] = mapped_column(Numeric(8, 4), default=Decimal("2.0"))
    max_daily_trades: Mapped[int] = mapped_column(sa.Integer, default=10)
    max_portfolio_exposure_pct: Mapped[Decimal] = mapped_column(Numeric(8, 4), default=Decimal(60))
    min_confidence_watchlist: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=Decimal(60))
    min_confidence_trade: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=Decimal(70))
    min_risk_reward_ratio: Mapped[Decimal] = mapped_column(Numeric(6, 3), default=Decimal("1.5"))
    slippage_bps: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal(10))
    taker_fee_bps: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal(10))
    trailing_stop_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=Decimal(2))
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class AgentState(Base):
    __tablename__ = "agent_state"

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), unique=True)
    state: Mapped[str] = mapped_column(String(12), default="running", server_default="running")
    paused_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    resumed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class TradeReview(Base):
    __tablename__ = "trade_reviews"

    id: Mapped[uuid.UUID] = _uuid_pk()
    trade_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("demo_trades.id"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    symbol: Mapped[str] = mapped_column(String(40))
    taken_by: Mapped[str] = mapped_column(String(8), default="agent")
    net_pnl: Mapped[Decimal] = mapped_column(Money)
    win: Mapped[bool] = mapped_column(default=False)
    entry_trend: Mapped[str | None] = mapped_column(String(16))
    exit_reason: Mapped[str] = mapped_column(String(20))
    planned_take_profit: Mapped[Decimal | None] = mapped_column(Money)
    planned_stop_loss: Mapped[Decimal | None] = mapped_column(Money)
    expected_rr: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    lesson: Mapped[str] = mapped_column(Text)
    holding_seconds: Mapped[int] = mapped_column(sa.Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)


class StrategyParam(Base):
    __tablename__ = "strategy_params"

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), unique=True)
    min_confidence_trade: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=Decimal(60))
    min_risk_reward_ratio: Mapped[Decimal] = mapped_column(Numeric(6, 3), default=Decimal("1.5"))
    trailing_stop_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=Decimal(2))
    risk_per_trade_pct: Mapped[Decimal] = mapped_column(Numeric(8, 4), default=Decimal("0.5"))
    version: Mapped[int] = mapped_column(sa.Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class StrategyWeights(Base):
    __tablename__ = "strategy_weights"

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), unique=True)
    weights: Mapped[dict] = mapped_column(JSONType)
    min_confidence_trade: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=Decimal(70))
    version: Mapped[int] = mapped_column(sa.Integer, default=1)
    source_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_runs.id"), nullable=True)
    adopted_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class StrategyOptimization(Base):
    __tablename__ = "strategy_optimizations"

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    applied: Mapped[bool] = mapped_column(default=False)
    reason: Mapped[str] = mapped_column(Text)
    proposed_params: Mapped[dict] = mapped_column(JSONType)
    baseline_metrics: Mapped[dict] = mapped_column(JSONType)
    candidate_metrics: Mapped[dict] = mapped_column(JSONType)
    oos_baseline: Mapped[dict | None] = mapped_column(JSONType)
    oos_candidate: Mapped[dict | None] = mapped_column(JSONType)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)


class AgentMemory(Base):
    __tablename__ = "agent_memory"

    id: Mapped[uuid.UUID] = _uuid_pk()
    kind: Mapped[str] = mapped_column(String(16))  # lesson | pattern | symbol_note
    symbol: Mapped[str | None] = mapped_column(String(40), nullable=True)
    text: Mapped[str] = mapped_column(Text)
    strength: Mapped[Decimal] = mapped_column(Numeric(8, 4), default=Decimal(1))
    source_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_runs.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)
    expires_at: Mapped[datetime | None] = mapped_column(nullable=True)


class RubricProfile(Base):
    __tablename__ = "rubric_profiles"

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    rule_params: Mapped[dict] = mapped_column(JSONType)  # rsi_band, adx_gate, bonuses
    version: Mapped[int] = mapped_column(sa.Integer, default=1)
    active: Mapped[bool] = mapped_column(default=False)
    source_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_runs.id"), nullable=True)
    adopted_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(64), index=True)
    entity_type: Mapped[str | None] = mapped_column(String(64))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict | None] = mapped_column(JSONType)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)
