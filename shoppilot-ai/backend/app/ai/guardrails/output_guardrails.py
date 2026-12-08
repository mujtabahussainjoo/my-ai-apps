"""Output guardrails: PII leakage, secret detection, grounding checks."""

from __future__ import annotations

from typing import ClassVar

import structlog

from app.ai.guardrails.base import (
    PII_PATTERNS,
    SECRET_PATTERNS,
    Guardrail,
    GuardrailVerdict,
    compile_any,
)

logger = structlog.get_logger(__name__)

_COMPILED_PII = compile_any(PII_PATTERNS)
_COMPILED_SECRET = compile_any(SECRET_PATTERNS)


class PiiLeakageGuardrail(Guardrail):
    """Prevents PII from leaking in generated responses."""

    name: ClassVar[str] = "output_pii"

    def check(self, content: str) -> GuardrailVerdict:
        """Block responses that emit raw PII."""
        flags: list[str] = []
        for pii_type, pattern in _COMPILED_PII:
            if pattern.search(content):
                flags.append(f"pii_leak:{pii_type}")
        if flags:
            return GuardrailVerdict(passed=False, flags=flags, reason="Response contains PII.")
        return GuardrailVerdict(passed=True)


class SecretLeakageGuardrail(Guardrail):
    """Prevents secrets/API keys from appearing in responses."""

    name: ClassVar[str] = "output_secret"

    def check(self, content: str) -> GuardrailVerdict:
        """Block responses that contain secret-shaped strings."""
        flags = [name for name, pattern in _COMPILED_SECRET if pattern.search(content)]
        if flags:
            return GuardrailVerdict(
                passed=False,
                flags=[f"secret_leak:{f}" for f in flags],
                reason="Response contains secret-shaped content.",
            )
        return GuardrailVerdict(passed=True)


class GroundingGuardrail:
    """Grounded-response check: the response must draw on the retrieved context.

    Deterministic overlap check — the response is blocked when it shares no
    meaningful token with the retrieved chunks (hallucination signal). Not a
    ``Guardrail`` subclass (extra ``context`` parameter).
    """

    name: ClassVar[str] = "grounding"

    def check(self, content: str, context: str) -> GuardrailVerdict:
        """Require token overlap between response and retrieved context."""
        response_tokens = self._tokens(content)
        context_tokens = set(self._tokens(context))
        if not context_tokens:
            # No context retrieved at all → nothing can be grounded.
            return GuardrailVerdict(
                passed=False,
                flags=["grounding:no_context"],
                reason="No retrieved context to ground the answer.",
            )
        overlap = response_tokens & context_tokens
        if len(overlap) < 3:
            return GuardrailVerdict(
                passed=False,
                flags=["grounding:low_overlap"],
                reason="Response does not reference the retrieved context.",
            )
        return GuardrailVerdict(passed=True, flags=["grounding:ok"])

    @staticmethod
    def _tokens(text: str) -> set[str]:
        """Content words (len>3, lowercased)."""
        import re

        return set(re.findall(r"[a-zA-Z]{4,}", text.lower()))


def run_output_guardrails(content: str, *, context: str | None = None) -> GuardrailVerdict:
    """Run the output pipeline; first block wins (fail closed)."""
    pipeline: tuple[Guardrail, ...] = (PiiLeakageGuardrail(), SecretLeakageGuardrail())
    for guardrail in pipeline:
        verdict = guardrail.check(content)
        if verdict.blocked:
            return verdict
    if context is not None:
        grounding = GroundingGuardrail().check(content, context)
        if grounding.blocked:
            return grounding
    return GuardrailVerdict(passed=True)
