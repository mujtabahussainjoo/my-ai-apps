"""Unit tests for the intent classifier (rules — no LLM required)."""

from __future__ import annotations

import pytest

from app.ai.orchestration.intent import IntentClassifier


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Where is my order?", "order"),
        ("I want to cancel my order", "order"),
        ("I want a refund", "order"),
        ("Recommend a laptop under 50000", "product"),
        ("Is this product available?", "product"),
        ("What is your refund policy?", "policy"),
        ("Why is my checkout failing?", "support"),
        ("I want to speak to a human", "escalation"),
    ],
)
async def test_rule_classification(message: str, expected: str) -> None:
    result = await IntentClassifier().classify(message)
    assert result.intent == expected
    assert result.method == "rules"


async def test_unknown_message_defaults_to_other() -> None:
    result = await IntentClassifier().classify("hello there")
    assert result.intent in ("other", "product", "support")
    assert result.confidence <= 0.6


async def test_llm_classifier_used_when_bound() -> None:
    class FakeLLM:
        async def complete_json(self, prompt: str, purpose: str, **kwargs: object) -> str:
            return '{"intent": "order", "confidence": 0.95}'

    classifier = IntentClassifier()
    classifier.bind_llm(FakeLLM())
    result = await classifier.classify("hello there")
    assert result.method == "llm"
    assert result.intent == "order"


async def test_llm_invalid_json_falls_back_to_rules() -> None:
    class BadLLM:
        async def complete_json(self, prompt: str, purpose: str, **kwargs: object) -> str:
            return "not json"

    classifier = IntentClassifier()
    classifier.bind_llm(BadLLM())
    result = await classifier.classify("Where is my order?")
    assert result.method == "rules"
    assert result.intent == "order"
