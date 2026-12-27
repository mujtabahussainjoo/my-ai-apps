from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.agents.schemas import ValidationResult


def validate_trade(
    evidence: dict[str, Any],
    action: str,
    entry_price: Decimal | None,
    stop_loss: Decimal | None,
    target_1: Decimal | None,
    target_2: Decimal | None,
    risk_reward_ratio: Decimal | None,
    position_size_quote: Decimal | None,
    timeframe: str,
    min_risk_reward: Decimal,
    min_notional: Decimal,
) -> ValidationResult:
    failures: list[str] = []
    warnings: list[str] = []

    ta = evidence.get("technical", {})
    if not ta.get("timeframes"):
        failures.append("no technical timeframe data available")
    else:
        ok_frames = [
            tf for tf, data in ta["timeframes"].items() if data.get("status") == "ok"
        ]
        if not ok_frames:
            failures.append("technical analysis present for no usable timeframe")
        if timeframe not in ok_frames:
            warnings.append(f"primary timeframe {timeframe} lacks sufficient data")

    if evidence.get("liquidity", {}).get("volume_24h_usd") is None:
        failures.append("24h volume unknown; liquidity unverifiable")

    if action in ("STRONG_BUY", "BUY"):
        if entry_price is None or entry_price <= 0:
            failures.append("missing or invalid entry price")
        if stop_loss is None or stop_loss <= 0:
            failures.append("missing or invalid stop loss")
        if entry_price and stop_loss and stop_loss >= entry_price:
            failures.append("stop loss must be below entry for spot long")
        if target_1 is None or (entry_price and target_1 <= entry_price):
            failures.append("target 1 must be above entry for spot long")
        if target_2 is not None and target_1 is not None and target_2 <= target_1:
            warnings.append("target 2 not above target 1")
        if risk_reward_ratio is None or risk_reward_ratio < min_risk_reward:
            failures.append(
                f"risk/reward {risk_reward_ratio} below required {min_risk_reward}"
            )
        if position_size_quote is None or position_size_quote < min_notional:
            failures.append(
                f"position size {position_size_quote} below exchange minimum {min_notional}"
            )
        market_price = evidence.get("market", {}).get("price")
        if market_price and entry_price:
            drift = abs(Decimal(str(market_price)) - entry_price) / Decimal(str(market_price))
            if drift > Decimal("0.03"):
                failures.append(
                    f"entry price drifted {float(drift) * 100:.1f}% from market price"
                )
                warnings.append("stale price data")
        fa = evidence.get("fundamental", {})
        if fa.get("status") == "no_data":
            warnings.append("fundamental data unavailable; decision relies on technical evidence")
        ta_score = evidence.get("scores", {}).get("technical")
        if ta_score is not None and ta_score < 45:
            warnings.append("technical score below 45; weak setup")

    if action in ("STRONG_BUY", "BUY", "WAIT") and not ta.get("timeframes"):
        failures.append("cannot recommend without any technical data")

    spot_compatible = action in ("STRONG_BUY", "BUY", "SELL", "EXIT", "HOLD", "WAIT", "AVOID")
    if not spot_compatible:
        failures.append("action is not spot-compatible")

    passed = len(failures) == 0
    return ValidationResult(passed=passed, failures=failures, warnings=warnings)
