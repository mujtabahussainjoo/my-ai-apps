"""Token budget accounting (heuristic estimator, provider-agnostic)."""

from __future__ import annotations


def estimate_tokens(text: str) -> int:
    """Estimate token count (~4 chars/token) without provider tokenizer deps."""
    if not text:
        return 0
    return max(1, len(text) // 4)


def estimate_messages_tokens(messages: list[dict[str, str]]) -> int:
    """Token estimate for a message list."""
    return sum(estimate_tokens(m.get("content", "")) for m in messages)
