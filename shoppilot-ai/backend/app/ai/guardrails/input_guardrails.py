"""Input guardrails: injection, jailbreak, PII, spam, size limits.

Deterministic-first: regex/heuristics decide, never an LLM. PII is masked in
context (sanitize) or blocks outright per policy.
"""

from __future__ import annotations

from typing import ClassVar

import structlog

from app.ai.guardrails.base import (
    INJECTION_PATTERNS,
    JAILBREAK_PATTERNS,
    PII_PATTERNS,
    Guardrail,
    GuardrailVerdict,
    compile_any,
)

logger = structlog.get_logger(__name__)

_SPAM_MAX_REPEAT_CHARS = 12
_SPAM_MAX_UPPERCASE_RATIO = 0.8
_SPAM_MIN_LEN_FOR_UPPERCASE = 40

_COMPILED_INJECTION = compile_any(INJECTION_PATTERNS)
_COMPILED_JAILBREAK = compile_any(JAILBREAK_PATTERNS)
_COMPILED_PII = compile_any(PII_PATTERNS)

PII_MASKS: dict[str, str] = {
    "email": "[email]",
    "phone": "[phone]",
    "credit_card": "[card]",
    "ssn": "[ssn]",
    "ip_address": "[ip]",
}


class PromptInjectionGuardrail(Guardrail):
    """Detects instruction-override and prompt-probing attempts."""

    name: ClassVar[str] = "prompt_injection"

    def check(self, content: str) -> GuardrailVerdict:
        """Fail closed on injection patterns."""
        matched = [name for name, pattern in _COMPILED_INJECTION if pattern.search(content)]
        if matched:
            return GuardrailVerdict(
                passed=False,
                flags=[f"prompt_injection:{m}" for m in matched],
                reason="Potential prompt injection detected.",
            )
        return GuardrailVerdict(passed=True)


class JailbreakGuardrail(Guardrail):
    """Detects jailbreak / restriction-bypass attempts."""

    name: ClassVar[str] = "jailbreak"

    def check(self, content: str) -> GuardrailVerdict:
        """Fail closed on jailbreak patterns."""
        matched = [name for name, pattern in _COMPILED_JAILBREAK if pattern.search(content)]
        if matched:
            return GuardrailVerdict(
                passed=False,
                flags=[f"jailbreak:{m}" for m in matched],
                reason="Potential jailbreak attempt detected.",
            )
        return GuardrailVerdict(passed=True)


class PiiGuardrail(Guardrail):
    """Detects PII; sanitizes (masks) content instead of always blocking."""

    name: ClassVar[str] = "pii"

    def check(self, content: str, *, block: bool = False) -> GuardrailVerdict:
        """Mask PII by default; block when policy requires."""
        flags: list[str] = []
        sanitized = content
        for pii_type, pattern in _COMPILED_PII:
            if pattern.search(sanitized):
                flags.append(f"pii:{pii_type}")
                sanitized = pattern.sub(PII_MASKS.get(pii_type, "[redacted]"), sanitized)
        if not flags:
            return GuardrailVerdict(passed=True)
        if block:
            return GuardrailVerdict(
                passed=False, flags=flags, reason="PII detected and policy blocks input."
            )
        return GuardrailVerdict(passed=True, flags=flags, sanitized=sanitized)


class SpamGuardrail(Guardrail):
    """Detects spammy/abusive input shapes (character floods, caps abuse)."""

    name: ClassVar[str] = "spam"

    def check(self, content: str) -> GuardrailVerdict:
        """Heuristic checks for repetitive or shouted content."""
        flags: list[str] = []
        if any(ch * _SPAM_MAX_REPEAT_CHARS in content for ch in set(content)):
            flags.append("spam:character_repeat")
        letters = [c for c in content if c.isalpha()]
        if len(content) >= _SPAM_MIN_LEN_FOR_UPPERCASE and letters:
            upper_ratio = sum(1 for c in letters if c.isupper()) / len(letters)
            if upper_ratio >= _SPAM_MAX_UPPERCASE_RATIO:
                flags.append("spam:excessive_uppercase")
        if flags:
            return GuardrailVerdict(passed=False, flags=flags, reason="Input appears spammy.")
        return GuardrailVerdict(passed=True)


class InputSizeGuardrail(Guardrail):
    """Enforces the maximum input length (default 4000 chars)."""

    name: ClassVar[str] = "input_size"

    def __init__(self, max_chars: int = 4000) -> None:
        self.max_chars = max_chars

    def check(self, content: str) -> GuardrailVerdict:
        """Block oversized input."""
        if len(content) > self.max_chars:
            return GuardrailVerdict(
                passed=False,
                flags=["input_size:too_long"],
                reason=f"Input exceeds {self.max_chars} characters.",
            )
        return GuardrailVerdict(passed=True)


def run_input_guardrails(content: str, *, max_chars: int = 4000) -> GuardrailVerdict:
    """Run the full input pipeline; first block wins (fail closed)."""
    pipeline: tuple[Guardrail, ...] = (
        InputSizeGuardrail(max_chars=max_chars),
        PromptInjectionGuardrail(),
        JailbreakGuardrail(),
        SpamGuardrail(),
    )
    merged_flags: list[str] = []
    for guardrail in pipeline:
        verdict = guardrail.check(content)
        if verdict.blocked:
            return verdict
        merged_flags.extend(verdict.flags)
    pii = PiiGuardrail().check(content)
    return GuardrailVerdict(passed=True, flags=merged_flags + pii.flags, sanitized=pii.sanitized)
