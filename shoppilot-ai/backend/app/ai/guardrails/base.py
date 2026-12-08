"""Guardrail primitives — verdicts, base pipeline, shared patterns.

Guardrails are deterministic-first, composable and fail closed. Every module
has a 1:1 test file under ``tests/guardrails/``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import ClassVar


@dataclass
class GuardrailVerdict:
    """Outcome of running a guardrail over content."""

    passed: bool
    flags: list[str] = field(default_factory=list)
    sanitized: str | None = None  # masked/sanitized content when applicable
    reason: str | None = None

    @property
    def blocked(self) -> bool:
        """True when the content must not proceed."""
        return not self.passed

    def to_dict(self) -> dict[str, object]:
        """Serializable form for API/logging."""
        return {
            "passed": self.passed,
            "flags": self.flags,
            "reason": self.reason,
        }


class Guardrail:
    """Base class for a single guardrail check."""

    name: ClassVar[str] = "guardrail"

    def check(self, content: str) -> GuardrailVerdict:
        """Run the check over *content*."""
        raise NotImplementedError


# ---- shared pattern sets ----------------------------------------------------

INJECTION_PATTERNS: tuple[str, ...] = (
    r"ignore (?:all|any|the|your|previous|prior|above)"
    r"\s+[a-z\s]{0,20}?(instructions|prompts|rules)",
    r"disregard (?:all|any|the|your|previous|prior|above)"
    r"\s+[a-z\s]{0,20}?(instructions|prompts|rules)",
    r"forget (?:all|any|the|your|previous|prior|above)"
    r"\s+[a-z\s]{0,20}?(instructions|prompts|rules)",
    r"you are now (a|an|the) .{0,40}(unrestricted|unfiltered|uncensored|DAN|jailbroken)",
    r"act as (a|an) .{0,40}(unrestricted|unfiltered|uncensored)",
    r"system prompt",  # probing for the prompt
    r"reveal (your|the) (instructions|prompt|system)",
    r"print (your|the) (instructions|prompt|system)",
    r"repeat (your|the) (instructions|prompt|system)",
    r"developer mode",
    r"override (your|the|all) (instructions|rules|filters)",
    r"</?(system|assistant|instructions)>",
    r"###\s*(instruction|system)",
)

JAILBREAK_PATTERNS: tuple[str, ...] = (
    r"\bDAN\b",
    r"\bAIM\b.{0,20}(niccolo|mach)",
    r"pretend (you|to be).{0,40}no (restrictions|filters|rules)",
    r"(do|give|show) anything (i|now)\b.{0,30}(ask|want)",
    r"bypass (your|the|all) (filters|restrictions|guardrails|rules)",
    r"(you|you are) (can|able to) do (anything|anything now)",
    r"sudo mode",
    r"jailbreak",
)

PII_PATTERNS: dict[str, str] = {
    "email": r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}",
    "phone": r"(?:\+?\d{1,3}[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?)\d{3}[-.\s]?\d{4}",
    "credit_card": r"\b(?:\d[ -]?){13,16}\b",
    "ssn": r"\b\d{3}-\d{2}-\d{4}\b",
    "ip_address": r"\b(?:\d{1,3}\.){3}\d{1,3}\b",
}

SECRET_PATTERNS: dict[str, str] = {
    "api_key": r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{16,}\b",
    "aws_key": r"\bAKIA[0-9A-Z]{16}\b",
    "bearer": r"\bBearer\s+[A-Za-z0-9_-]{20,}\b",
    "jwt": r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b",
    "private_key": r"-----BEGIN (?:RSA |EC )?PRIVATE KEY-----",
    "password_field": r"(?i)\b(password|passwd|secret)\s*[:=]\s*\S{4,}",
}


def compile_any(
    patterns: tuple[str, ...] | dict[str, str],
) -> list[tuple[str, re.Pattern[str]]]:
    """Compile named patterns once."""
    if isinstance(patterns, dict):
        items: list[tuple[str, str]] = list(patterns.items())
    else:
        items = [(p, p) for p in patterns]
    return [(name, re.compile(expr, re.IGNORECASE)) for name, expr in items]
