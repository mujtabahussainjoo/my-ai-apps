"""Dynamic quick-reply suggestions for the chatbot.

Layers:
- :data:`SUGGESTION_CATALOG` — predefined, eCommerce-domain suggestions
  (products / orders / shipping / returns / payments / support) mapped to
  stable intent ids.
- :class:`IntentBasedSuggestions` — deterministic, zero-cost suggestions from
  the turn's domain + conversation stage + auth state (no LLM call when these
  are sufficient).
- :class:`SuggestionGenerator` — LLM-generated contextual suggestions for
  ambiguous turns (strict JSON output, best-effort).
- :class:`SuggestionValidator` — structural + privacy validation before
  anything reaches the client.
- :class:`SuggestionService` — orchestrates the layers with fallbacks.

Suggestions never expose private data: every item is validated against PII
and order-identifier patterns, and account/order-bound suggestions are
replaced by login-first suggestions for guests.
"""

from __future__ import annotations

import json
import re
from typing import Any

import structlog

logger = structlog.get_logger(__name__)

MAX_SUGGESTIONS = 5
MIN_SUGGESTIONS = 3
MAX_WORDS = 6
MIN_WORDS = 2

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_ORDER_ID_RE = re.compile(r"\b\d{6,}\b")
_MASK_TOKEN_RE = re.compile(r"\[(email|phone|card|ssn|ip)\]", re.IGNORECASE)
_PII_HINT_RE = re.compile(r"\b(password|otp|cvv|credit card|card number)\b", re.IGNORECASE)

# Suggestion intents that only make sense for a logged-in account owner.
_LOGIN_ONLY_INTENTS = frozenset(
    {
        "order_tracking",
        "view_order_details",
        "cancel_order",
        "download_invoice",
        "refund_status",
        "initiate_return",
        "exchange_product",
        "payment_failed",
    }
)

# Suggestion intents that require the store (Magento) integration.
_MAGENTO_INTENTS = frozenset(
    {
        "order_tracking",
        "view_order_details",
        "cancel_order",
        "download_invoice",
        "similar_products",
        "compare_products",
        "check_availability",
        "product_specs",
        "cheaper_alternatives",
    }
)


class Suggestion:
    """One quick-reply suggestion rendered as a pill chip."""

    __slots__ = ("label", "type", "intent")

    def __init__(self, label: str, type_: str = "prompt", intent: str | None = None) -> None:
        self.label = label.strip()
        self.type = type_ if type_ in ("action", "prompt") else "prompt"
        self.intent = intent

    def to_payload(self) -> dict[str, str | None]:
        """Structured JSON shape delivered to clients."""
        return {"label": self.label, "type": self.type, "intent": self.intent}

    @classmethod
    def from_payload(cls, payload: Any) -> Suggestion | None:
        """Parse one suggestion from LLM/client JSON; None when invalid."""
        if not isinstance(payload, dict):
            return None
        label = payload.get("label")
        if not isinstance(label, str) or not label.strip():
            return None
        return cls(label, str(payload.get("type", "prompt")), payload.get("intent"))

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Suggestion({self.label!r}, {self.type}, {self.intent})"


def _build_catalog() -> dict[str, Suggestion]:
    """Predefined catalog: intent id → suggestion (label + type)."""
    specs: list[tuple[str, str, str]] = [
        # Products
        ("View similar products", "action", "similar_products"),
        ("Compare products", "action", "compare_products"),
        ("Check availability", "prompt", "check_availability"),
        ("View specifications", "prompt", "product_specs"),
        ("Find cheaper alternatives", "prompt", "cheaper_alternatives"),
        # Orders (account-bound)
        ("Track my order", "action", "order_tracking"),
        ("View order details", "action", "view_order_details"),
        ("Cancel my order", "action", "cancel_order"),
        ("Download invoice", "action", "download_invoice"),
        ("Contact support", "prompt", "contact_support"),
        # Shipping
        ("Shipping information", "prompt", "shipping_information"),
        ("Delivery estimate", "prompt", "delivery_estimate"),
        ("Shipping charges", "prompt", "shipping_charges"),
        ("International shipping", "prompt", "international_shipping"),
        # Returns and refunds
        ("Returns policy", "prompt", "return_policy"),
        ("Initiate a return", "action", "initiate_return"),
        ("Check refund status", "action", "refund_status"),
        ("Exchange product", "action", "exchange_product"),
        # Payments
        ("Payment methods", "prompt", "payment_methods"),
        ("Payment failed", "prompt", "payment_failed"),
        ("Refund information", "prompt", "refund_information"),
        ("Payment security", "prompt", "payment_security"),
        # Customer support
        ("Create support ticket", "action", "create_ticket"),
        ("Talk to a human agent", "action", "talk_to_human"),
        ("Frequently asked questions", "prompt", "faq"),
        # Auth fallback for guests
        ("Log in to view my orders", "action", "login"),
    ]
    return {intent: Suggestion(label, type_, intent) for label, type_, intent in specs}


SUGGESTION_CATALOG: dict[str, Suggestion] = _build_catalog()
CATALOG_INTENT_IDS = frozenset(SUGGESTION_CATALOG)


class IntentBasedSuggestions:
    """Deterministic domain + stage + auth aware suggestions (no LLM)."""

    def __init__(self, catalog: dict[str, Suggestion] | None = None) -> None:
        self._catalog = catalog or SUGGESTION_CATALOG

    def for_turn(
        self,
        *,
        domain: str,
        stage: str,  # "resolved" | "no_results" | "ask"
        logged_in: bool,
        magento_enabled: bool = True,
    ) -> list[Suggestion]:
        """Build 3–5 suggestions from the predefined catalog.

        Guest + account-bound intents → login-first suggestions; commerce
        suggestions that need the store integration are dropped when it is
        unconfigured.
        """
        ids = self._intent_ids(domain, stage, logged_in)
        suggestions = [
            self._catalog[i]
            for i in ids
            if i in self._catalog and (magento_enabled or i not in _MAGENTO_INTENTS)
        ]
        if len(suggestions) < MIN_SUGGESTIONS:
            # Integration-dependent chips dropped → backfill store-agnostic ones.
            backfill = (
                "return_policy",
                "shipping_information",
                "create_ticket",
                "talk_to_human",
                "faq",
            )
            for i in backfill:
                item = self._catalog.get(i)
                if item is not None and all(item.label != s.label for s in suggestions):
                    suggestions.append(item)
                if len(suggestions) >= MIN_SUGGESTIONS:
                    break
        return self._finalize(suggestions, logged_in=logged_in)

    def _intent_ids(self, domain: str, stage: str, logged_in: bool) -> list[str]:
        """Ordered suggestion intent ids for the turn context."""
        if domain == "order":
            if not logged_in:
                # Privacy: suggest login first, never account-bound actions.
                return ["login", "create_ticket", "return_policy", "shipping_information"]
            if stage == "resolved":
                return ["view_order_details", "cancel_order", "download_invoice", "contact_support"]
            return ["order_tracking", "view_order_details", "contact_support", "return_policy"]
        if domain == "product":
            if stage == "no_results":
                return ["cheaper_alternatives", "create_ticket", "shipping_information"]
            if stage == "resolved":
                return [
                    "similar_products",
                    "check_availability",
                    "compare_products",
                    "product_specs",
                ]
            return ["check_availability", "product_specs", "return_policy", "shipping_information"]
        if domain == "shipping":
            return [
                "shipping_information",
                "delivery_estimate",
                "shipping_charges",
                "international_shipping",
            ]
        if domain == "returns":
            return ["return_policy", "initiate_return", "refund_status", "refund_information"]
        if domain == "payments":
            return ["payment_methods", "payment_failed", "refund_information", "payment_security"]
        if domain == "support":
            return ["create_ticket", "talk_to_human", "faq", "return_policy"]
        # "other"/escalation: support-leaning defaults
        return ["create_ticket", "faq", "return_policy", "talk_to_human"]

    def _finalize(self, suggestions: list[Suggestion], *, logged_in: bool) -> list[Suggestion]:
        """Keep ≤ MAX, enforce privacy rules, avoid duplicates."""
        seen: set[str] = set()
        unique: list[Suggestion] = []
        for s in suggestions:
            key = s.label.casefold()
            if key in seen:
                continue
            seen.add(key)
            unique.append(s)
        if not logged_in:
            # Belt-and-braces: never hand a guest an account-bound action.
            unique = [s for s in unique if s.intent not in _LOGIN_ONLY_INTENTS]
        return unique[:MAX_SUGGESTIONS]


class SuggestionValidator:
    """Structural + privacy validation of generated suggestions."""

    @staticmethod
    def normalize(raw: list[Any]) -> list[Suggestion]:
        """Parse, dedupe, sanitize and clamp to MAX_SUGGESTIONS."""
        validated: list[Suggestion] = []
        seen: set[str] = set()
        for item in raw:
            suggestion = item if isinstance(item, Suggestion) else Suggestion.from_payload(item)
            if suggestion is None:
                continue
            label = suggestion.label
            words = len(label.split())
            if not (MIN_WORDS <= words <= MAX_WORDS):
                continue
            if _EMAIL_RE.search(label) or _ORDER_ID_RE.search(label):
                continue  # never leak contact or order identifiers
            if _MASK_TOKEN_RE.search(label) or _PII_HINT_RE.search(label):
                continue
            key = label.casefold()
            if key in seen:
                continue
            seen.add(key)
            validated.append(Suggestion(label, suggestion.type, suggestion.intent))
            if len(validated) >= MAX_SUGGESTIONS:
                break
        return validated


class SuggestionGenerator:
    """LLM-generated contextual suggestions (best-effort, strict JSON)."""

    def __init__(self, llm: Any) -> None:
        self._llm = llm

    async def available(self, tenant_id: Any) -> bool:
        """The suggestions purpose reuses the conversation model when unset."""
        for purpose in ("suggestions", "conversation"):
            if await self._llm.available(tenant_id, purpose):
                return True
        return False

    async def generate(
        self,
        *,
        tenant_id: Any,
        intent: str,
        message: str,
        response: str,
        logged_in: bool,
    ) -> list[Suggestion]:
        """Generate 3–5 contextual suggestions; empty list on any failure."""
        purpose = "suggestions"
        if not await self._llm.available(tenant_id, purpose):
            purpose = "conversation"
            if not await self._llm.available(tenant_id, purpose):
                return []
        prompt = self._prompt(
            intent=intent, message=message, response=response, logged_in=logged_in
        )
        try:
            llm_response = await self._llm.complete(
                [{"role": "user", "content": prompt}],
                tenant_id,
                purpose,
                max_output_tokens=200,
                temperature=0.3,
            )
        except Exception:  # noqa: BLE001 — suggestions must never break a turn
            logger.info("suggestions.llm_failed")
            return []
        return self._parse(llm_response.content)

    def _prompt(self, *, intent: str, message: str, response: str, logged_in: bool) -> str:
        auth_rule = (
            "The customer is logged in."
            if logged_in
            else "The customer is NOT logged in — account or order actions must "
            "be phrased as asking them to log in first."
        )
        return (
            "Suggest 3-5 short follow-up quick replies for an eCommerce chat.\n"
            "Rules: each 2-6 words, actionable, relevant to the latest exchange, "
            "no duplicates, no private data (emails, order numbers, payment info), "
            f"only things a webstore assistant can do. {auth_rule}\n"
            f"Detected intent: {intent}.\n"
            'Reply with ONLY JSON: {"suggestions": [{"label": str, "type": '
            '"action"|"prompt", "intent": str|null}]}\n\n'
            f"Customer: {message[-300:]}\n"
            f"Assistant: {response[-400:]}"
        )

    def _parse(self, content: str) -> list[Suggestion]:
        """Extract the suggestions JSON from the LLM reply."""
        try:
            start = content.index("{")
            end = content.rindex("}") + 1
            data = json.loads(content[start:end])
        except (ValueError, TypeError):
            logger.info("suggestions.llm_unparseable")
            return []
        raw = data.get("suggestions") if isinstance(data, dict) else None
        if not isinstance(raw, list):
            return []
        return SuggestionValidator.normalize(raw)


class SuggestionService:
    """Orchestrates intent-based + LLM suggestions with fallbacks.

    Fast path: turns with a known domain and sufficient catalog coverage skip
    the LLM entirely. Ambiguous turns get one validated LLM pass, with the
    predefined set as fallback. Static sets are cached per context key.
    """

    LLM_INTENTS = frozenset({"other", "escalation"})

    def __init__(self, llm: Any) -> None:
        self._llm = llm
        self._intent_based = IntentBasedSuggestions()
        self._generator = SuggestionGenerator(llm)
        self._cache: dict[tuple[str, str, bool, bool], list[Suggestion]] = {}

    async def for_turn(
        self,
        *,
        tenant_id: Any,
        intent: str | None,
        stage: str,
        message: str,
        response: str,
        logged_in: bool,
        magento_enabled: bool = True,
        agent_suggestions: list[str] | None = None,
    ) -> list[dict[str, str | None]]:
        """Structured suggestion payloads for one turn.

        ``agent_suggestions`` (plain strings from the specialist agent, e.g.
        "Cancel order 000000001") are the most contextual and win; then LLM
        suggestions for ambiguous turns; then the predefined catalog.
        """
        intent = intent or "other"
        domain = self._domain(intent, message, response)
        cache_key = (domain, stage, logged_in, magento_enabled)
        base = self._cache.get(cache_key)
        if base is None:
            base = self._intent_based.for_turn(
                domain=domain,
                stage=stage,
                logged_in=logged_in,
                magento_enabled=magento_enabled,
            )
            self._cache[cache_key] = base

        agent_chips = SuggestionValidator.normalize(
            [{"label": s, "type": "prompt", "intent": None} for s in (agent_suggestions or [])]
        )

        generated: list[Suggestion] = []
        if intent in self.LLM_INTENTS and await self._generator.available(tenant_id):
            generated = await self._generator.generate(
                tenant_id=tenant_id,
                intent=intent,
                message=message,
                response=response,
                logged_in=logged_in,
            )
            generated = SuggestionValidator.normalize(generated)
            # Guests never receive account-bound suggestions.
            if not logged_in:
                generated = [s for s in generated if s.intent not in _LOGIN_ONLY_INTENTS]

        merged = agent_chips + generated + base
        seen: set[str] = set()
        unique: list[Suggestion] = []
        for s in merged:
            key = s.label.casefold()
            if key in seen:
                continue
            seen.add(key)
            unique.append(s)
        return [s.to_payload() for s in unique[:MAX_SUGGESTIONS]]

    @staticmethod
    def _domain(intent: str, message: str, response: str) -> str:
        """Refine the classifier intent into an eCommerce suggestion domain."""
        if intent == "order":
            return "order"
        if intent == "product":
            return "product"
        text = f"{message} {response}".lower()
        if "shipping" in text or "deliver" in text:
            return "shipping"
        if "refund" in text or "return" in text:
            return "returns"
        if "payment" in text:
            return "payments"
        if intent == "support":
            return "support"
        if intent == "policy":
            return "returns"
        return "other"
