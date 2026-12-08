"""Intent classification — LLM-backed with deterministic rule fallback."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

import structlog

logger = structlog.get_logger(__name__)

INTENTS = (
    "order",
    "product",
    "policy",
    "support",
    "escalation",
    "other",
)


@dataclass(frozen=True)
class IntentResult:
    """Classification outcome."""

    intent: str
    confidence: float
    method: str  # llm | rules


_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "escalation",
        (
            "speak to a human",
            "talk to a human",
            "human agent",
            "real person",
            "manager",
            "supervisor",
            "complain",
            "frustrated",
            "angry",
            "unacceptable",
            "cancel my account",
        ),
    ),
    (
        "order",
        (
            "order",
            "cancel",
            "return",
            "refund",
            "shipment",
            "shipped",
            "delivery",
            "track",
            "package",
            "where is my order",
            "invoice",
            "purchase",
        ),
    ),
    (
        "product",
        (
            "product",
            "available",
            "stock",
            "price",
            "recommend",
            "compare",
            "laptop",
            "buy",
            "catalog",
            "item",
            "specs",
            "discount",
            "cheaper",
        ),
    ),
    (
        "policy",
        (
            "policy",
            "refund policy",
            "return policy",
            "warranty",
            "shipping policy",
            "faq",
            "how long does",
            "exchange policy",
            "terms",
            "privacy",
        ),
    ),
    (
        "support",
        (
            "not working",
            "error",
            "broken",
            "help",
            "troubleshoot",
            "issue",
            "problem",
            "bug",
            "support",
            "checkout failing",
            "crash",
            "fail",
        ),
    ),
)


class IntentClassifier:
    """Two-tier classifier: LLM (when available) with deterministic fallback."""

    def __init__(self) -> None:
        self._llm: Any = None

    def bind_llm(self, llm: Any) -> None:
        """Bind an LLM client (optional)."""
        self._llm = llm

    async def classify(
        self, message: str, history: list[dict[str, str]] | None = None
    ) -> IntentResult:
        """Classify the customer message into an intent."""
        llm_result = await self._classify_with_llm(message)
        if llm_result is not None:
            return llm_result
        return self._classify_with_rules(message)

    async def _classify_with_llm(self, message: str) -> IntentResult | None:
        """JSON-classification prompt; None when LLM unavailable/invalid."""
        if self._llm is None:
            return None
        prompt = (
            "Classify the customer message into exactly one intent:\n"
            + ", ".join(INTENTS)
            + '\nReply with JSON only: {"intent": "<intent>", "confidence": <0-1>}\n'
            f"Message: {message}"
        )
        try:
            response = await self._llm.complete_json(
                prompt, purpose="intent_classification", max_tokens=32
            )
            data = json.loads(re.sub(r"```json|```", "", response).strip())
            intent = str(data.get("intent", "")).strip().lower()
            confidence = float(data.get("confidence", 0.0))
            if intent in INTENTS and 0.0 <= confidence <= 1.0:
                return IntentResult(intent=intent, confidence=confidence, method="llm")
        except Exception as exc:  # noqa: BLE001 — fallback to rules on any failure
            logger.info("intent.llm_fallback", error=str(exc))
        return None

    @staticmethod
    def _classify_with_rules(message: str) -> IntentResult:
        """Keyword scoring — always available, no dependencies."""
        lowered = message.lower()
        scores = {intent: 0 for intent in INTENTS}
        best_intent, best_score = "other", 0
        for intent, keywords in _RULES:
            score = sum(1 for kw in keywords if kw in lowered)
            scores[intent] = score
            if score > best_score:
                best_intent, best_score = intent, score
        confidence = min(0.6, 0.3 + 0.1 * best_score) if best_score else 0.3
        return IntentResult(intent=best_intent, confidence=confidence, method="rules")
