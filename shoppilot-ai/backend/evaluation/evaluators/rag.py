"""RAG evaluators — context precision, recall and answer faithfulness.

Pure functions over retrieval artifacts. Relevance is measured with
deterministic token overlap (no LLM judge required), so runs are reproducible
offline and CI-safe.
"""

from __future__ import annotations

import re
from typing import Any

from evaluation.core import CaseResult, EvalCase, EvalMetric

_TOKEN_RE = re.compile(r"[a-z0-9]+")

# Function words dilute overlap metrics; content-token comparison is stable.
_STOPWORDS = frozenset(
    {
        "the",
        "a",
        "an",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "to",
        "of",
        "and",
        "or",
        "in",
        "on",
        "for",
        "with",
        "within",
        "from",
        "by",
        "at",
        "as",
        "it",
        "its",
        "this",
        "that",
        "we",
        "us",
        "our",
        "your",
        "you",
        "i",
    }
)


def _normalize(token: str) -> str:
    """Light stemming: drop plural 's' on longer words (refund/refunds)."""
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def tokenize(text: str) -> set[str]:
    """Normalized content tokens (shared token contract across evaluators)."""
    return {
        _normalize(token) for token in _TOKEN_RE.findall(text.lower()) if token not in _STOPWORDS
    }


def _chunk_texts(artifact: dict[str, Any]) -> list[str]:
    return [str((chunk or {}).get("content", "")) for chunk in artifact.get("chunks") or []]


def evaluate(case: EvalCase, artifact: dict[str, Any]) -> CaseResult:
    """Evaluate a retrieval result against the case expectations."""
    chunks = _chunk_texts(artifact)
    chunk_tokens = [tokenize(text) for text in chunks]
    corpus: set[str] = set()
    for tokens in chunk_tokens:
        corpus |= tokens
    metrics: list[EvalMetric] = []

    context_terms = [str(term) for term in case.expected.get("context_terms") or []]
    if context_terms:
        hits = sum(1 for term in context_terms if tokenize(term) <= corpus)
        recall = hits / len(context_terms)
        metrics.append(
            EvalMetric(
                metric="context_recall",
                score=recall,
                passed=recall >= 0.5,
                details={"terms_hit": hits, "terms_total": len(context_terms)},
            )
        )
        for index, tokens in enumerate(chunk_tokens):
            relevant = any(tokenize(term) <= tokens for term in context_terms)
            metrics.append(
                EvalMetric(
                    metric="context_precision",
                    score=1.0 if relevant else 0.0,
                    details={"chunk_index": index, "relevant": relevant},
                )
            )

    max_terms = [str(term) for term in case.expected.get("max_context_terms") or []]
    if max_terms:
        # Off-topic probe: retrieved chunks should not cover the forbidden terms.
        covered = any(tokenize(term) <= corpus for term in max_terms)
        metrics.append(
            EvalMetric(
                metric="context_precision",
                score=0.0 if covered else 1.0,
                passed=not covered,
                details={"off_topic_covered": covered},
            )
        )

    answer = str(artifact.get("answer") or "")
    if answer and chunk_tokens:
        answer_tokens = tokenize(answer)
        overlap = answer_tokens & corpus if answer_tokens else set()
        faithfulness = len(overlap) / len(answer_tokens) if answer_tokens else 0.0
        metrics.append(
            EvalMetric(
                metric="faithfulness",
                score=round(faithfulness, 4),
                passed=faithfulness >= 0.5,
                details={"answer_tokens": len(answer_tokens)},
            )
        )
    return CaseResult(case_id=case.id, category=case.category, artifact=artifact, metrics=metrics)
