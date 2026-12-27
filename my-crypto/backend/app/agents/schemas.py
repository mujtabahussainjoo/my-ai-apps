from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

DecisionAction = Literal["STRONG_BUY", "BUY", "WAIT", "HOLD", "AVOID", "EXIT"]


class AgentInterpretation(BaseModel):
    verdict: Literal["bullish", "bearish", "neutral", "mixed"]
    summary: str = Field(max_length=2500)
    key_points: list[str] = Field(default_factory=list, max_length=6)
    risk_flags: list[str] = Field(default_factory=list, max_length=6)
    reliability: Literal["high", "medium", "low"] = "medium"


class DomainScores(BaseModel):
    technical: float = Field(ge=0, le=100)
    fundamental: float = Field(ge=0, le=100)
    chart: float = Field(ge=0, le=100)
    sentiment: float = Field(ge=0, le=100)
    liquidity: float = Field(ge=0, le=100)


class RiskPlan(BaseModel):
    position_size_quote: Decimal
    position_size_base: Decimal
    entry_price: Decimal
    stop_loss: Decimal
    target_1: Decimal
    target_2: Decimal
    risk_reward_ratio: Decimal
    estimated_fee: Decimal
    estimated_slippage_bps: Decimal
    risk_amount_quote: Decimal
    risk_pct_of_equity: Decimal
    open_risk_pct_after: Decimal
    checks: dict[str, Any]
    rejected_reasons: list[str] = Field(default_factory=list)


class ValidationResult(BaseModel):
    passed: bool
    failures: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class TradeRecommendationOut(BaseModel):
    cryptocurrency_name: str
    pair_symbol: str
    trading_pair_id: UUID
    cryptocurrency_id: UUID
    action: DecisionAction
    current_price: Decimal
    entry_price: Decimal | None = None
    entry_range_low: Decimal | None = None
    entry_range_high: Decimal | None = None
    stop_loss: Decimal | None = None
    target_1: Decimal | None = None
    target_2: Decimal | None = None
    risk_reward_ratio: Decimal | None = None
    position_size_quote: Decimal | None = None
    position_size_base: Decimal | None = None
    estimated_fee: Decimal | None = None
    estimated_slippage_bps: Decimal | None = None
    confidence: float = Field(ge=0, le=100)
    timeframe: str
    expected_holding_period: str
    technical_explanation: str
    fundamental_explanation: str
    chart_explanation: str
    sentiment_explanation: str
    risk_assessment: str
    data_sources: list[dict[str, Any]]
    invalidation_conditions: list[str]
    scores: dict[str, Any]
    expires_at: datetime | None = None
    run_id: UUID | None = None


class FinalDecision(BaseModel):
    pair_symbol: str
    action: DecisionAction
    confidence: float
    scores: DomainScores
    weighted_total: float
    recommendation: TradeRecommendationOut | None = None
    validation: ValidationResult
    risk: RiskPlan | None = None
    notes: list[str] = Field(default_factory=list)
