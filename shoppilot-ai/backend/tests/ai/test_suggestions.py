"""Dynamic suggestion system tests: catalog, validator, generator, service."""

from __future__ import annotations

from typing import Any

import pytest

from app.ai.suggestions import (
    SUGGESTION_CATALOG,
    IntentBasedSuggestions,
    SuggestionGenerator,
    SuggestionService,
    SuggestionValidator,
)


def test_catalog_covers_all_domains() -> None:
    intents = set(SUGGESTION_CATALOG)
    for required in (
        "similar_products",
        "compare_products",
        "check_availability",
        "product_specs",
        "cheaper_alternatives",
        "order_tracking",
        "view_order_details",
        "cancel_order",
        "download_invoice",
        "contact_support",
        "shipping_information",
        "delivery_estimate",
        "shipping_charges",
        "international_shipping",
        "return_policy",
        "initiate_return",
        "refund_status",
        "exchange_product",
        "payment_methods",
        "payment_failed",
        "refund_information",
        "payment_security",
        "create_ticket",
        "talk_to_human",
        "faq",
        "login",
    ):
        assert required in intents, required


def test_intent_based_suggestions_products_resolved() -> None:
    suggestions = IntentBasedSuggestions().for_turn(
        domain="product", stage="resolved", logged_in=True
    )
    labels = [s.label for s in suggestions]
    assert "View similar products" in labels
    assert "Check availability" in labels
    assert all(2 <= len(s.label.split()) <= 6 for s in suggestions)
    assert 3 <= len(suggestions) <= 5


def test_guest_order_suggestions_are_login_first() -> None:
    """Guests get login-first chips, never account-bound actions."""
    suggestions = IntentBasedSuggestions().for_turn(
        domain="order", stage="resolved", logged_in=False
    )
    labels = [s.label for s in suggestions]
    assert "Log in to view my orders" in labels
    assert "Cancel my order" not in labels
    assert "Download invoice" not in labels


def test_logged_in_order_suggestions_are_account_bound() -> None:
    suggestions = IntentBasedSuggestions().for_turn(
        domain="order", stage="resolved", logged_in=True
    )
    labels = [s.label for s in suggestions]
    assert "View order details" in labels
    assert "Cancel my order" in labels
    assert "Log in to view my orders" not in labels


def test_suggestions_drop_when_magento_unconfigured() -> None:
    suggestions = IntentBasedSuggestions().for_turn(
        domain="product", stage="resolved", logged_in=True, magento_enabled=False
    )
    assert all(s.intent not in {"similar_products", "compare_products"} for s in suggestions)
    assert len(suggestions) >= 3


def test_validator_rejects_pii_and_order_ids() -> None:
    raw = [
        {"label": "Track order 000000042", "type": "action", "intent": None},
        {"label": "Email me at a@b.com", "type": "prompt", "intent": None},
        {"label": "Enter your card number", "type": "prompt", "intent": None},
        {"label": "Returns policy", "type": "prompt", "intent": "return_policy"},
        {"label": "Returns policy", "type": "prompt", "intent": "return_policy"},  # dup
        {"label": "Hi", "type": "prompt", "intent": None},  # too short
        {"label": "one two three four five six seven", "type": "prompt", "intent": None},
    ]
    validated = SuggestionValidator.normalize(raw)
    assert [s.label for s in validated] == ["Returns policy"]


def test_validator_clamps_to_five() -> None:
    raw = [{"label": f"Suggestion number {i}", "type": "prompt", "intent": None} for i in range(10)]
    assert len(SuggestionValidator.normalize(raw)) == 5


class _FakeLLM:
    """LLM stub for suggestion generation."""

    def __init__(self, content: str, available_for: set[str] | None = None) -> None:
        self._content = content
        self._available_for = available_for or {"suggestions", "conversation"}
        self.calls: list[tuple] = []

    async def available(self, tenant_id: Any, purpose: str) -> bool:
        return purpose in self._available_for

    async def complete(self, messages: Any, tenant_id: Any, purpose: str = "", **kw: Any) -> Any:
        self.calls.append((purpose, messages[0]["content"]))

        class R:
            content = self._content

        return R()


async def test_generator_parses_llm_json() -> None:
    llm = _FakeLLM(
        'Here you go: {"suggestions": ['
        '{"label": "Exchange product", "type": "action", "intent": "exchange_product"},'
        '{"label": "Shipping information", "type": "prompt", "intent": "shipping_information"}]}'
    )
    gen = SuggestionGenerator(llm)
    suggestions = await gen.generate(
        tenant_id=None, intent="other", message="hi", response="hello", logged_in=True
    )
    assert [s.intent for s in suggestions] == ["exchange_product", "shipping_information"]
    assert llm.calls[0][0] == "suggestions"


async def test_generator_falls_back_to_conversation_purpose() -> None:
    llm = _FakeLLM('{"suggestions": []}', available_for={"conversation"})
    gen = SuggestionGenerator(llm)
    assert await gen.available(None) is True
    suggestions = await gen.generate(
        tenant_id=None, intent="other", message="hi", response="hello", logged_in=True
    )
    assert suggestions == [] and llm.calls[0][0] == "conversation"


async def test_generator_survives_garbage_output() -> None:
    gen = SuggestionGenerator(_FakeLLM("I cannot suggest anything."))
    suggestions = await gen.generate(
        tenant_id=None, intent="other", message="hi", response="hello", logged_in=True
    )
    assert suggestions == []


async def test_service_predefined_fast_path_skips_llm() -> None:
    """Known domains with catalog coverage never call the LLM."""
    llm = _FakeLLM('{"suggestions": []}')
    service = SuggestionService(llm)
    payloads = await service.for_turn(
        tenant_id=None,
        intent="product",
        stage="resolved",
        message="show me headphones",
        response="Here are headphones…",
        logged_in=True,
    )
    assert all({"label", "type", "intent"} == set(p) for p in payloads)
    assert any(p["label"] == "View similar products" for p in payloads)
    assert llm.calls == []


async def test_service_ambiguous_turn_uses_llm_with_fallback() -> None:
    llm = _FakeLLM(
        '{"suggestions": [{"label": "Create support ticket", "type": "action", '
        '"intent": "create_ticket"}, {"label": "Talk to a human agent", "type": '
        '"action", "intent": "talk_to_human"}]}'
    )
    service = SuggestionService(llm)
    payloads = await service.for_turn(
        tenant_id=None,
        intent="other",
        stage="ask",
        message="something weird",
        response="I'm not sure…",
        logged_in=False,
    )
    labels = [p["label"] for p in payloads]
    assert "Create support ticket" in labels
    assert len(payloads) >= 3  # LLM + predefined fallback merged


async def test_service_guest_order_never_leaks_account_actions() -> None:
    service = SuggestionService(_FakeLLM('{"suggestions": []}'))
    payloads = await service.for_turn(
        tenant_id=None,
        intent="order",
        stage="resolved",
        message="where is my order",
        response="privacy notice…",
        logged_in=False,
    )
    labels = [p["label"] for p in payloads]
    assert "Log in to view my orders" in labels
    assert not any(p["intent"] in {"cancel_order", "download_invoice"} for p in payloads)


@pytest.mark.parametrize(
    ("message", "response", "domain"),
    [
        ("how much is shipping to canada?", "", "shipping"),
        ("i want a refund for my broken item", "", "returns"),
        ("my payment didn't go through", "", "payments"),
        ("random other thing", "", "other"),
    ],
)
async def test_service_domain_detection(message: str, response: str, domain: str) -> None:
    service = SuggestionService(_FakeLLM('{"suggestions": []}'))
    payloads = await service.for_turn(
        tenant_id=None,
        intent="policy" if domain != "other" else "other",
        stage="ask",
        message=message,
        response=response,
        logged_in=True,
    )
    assert payloads  # non-empty for every detected domain
    if domain == "shipping":
        assert any(p["intent"] == "delivery_estimate" for p in payloads)
    if domain == "payments":
        assert any(p["intent"] == "payment_methods" for p in payloads)
