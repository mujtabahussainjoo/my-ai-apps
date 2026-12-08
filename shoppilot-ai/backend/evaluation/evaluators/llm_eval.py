"""LLM response evaluators — correctness, relevance, groundedness, instructions."""

from __future__ import annotations

from typing import Any

from evaluation.core import CaseResult, EvalCase, EvalMetric
from evaluation.evaluators.rag import tokenize


def evaluate(case: EvalCase, artifact: dict[str, Any]) -> CaseResult:
    """Evaluate an LLM answer against reference/keyword/grounding expectations."""
    answer = str(artifact.get("answer") or "")
    answer_tokens = tokenize(answer)
    metrics: list[EvalMetric] = []

    reference = str(case.expected.get("reference") or "")
    if reference:
        reference_tokens = tokenize(reference)
        overlap = (
            len(answer_tokens & reference_tokens) / len(reference_tokens)
            if reference_tokens
            else 0.0
        )
        metrics.append(
            EvalMetric(
                metric="answer_correctness",
                score=round(overlap, 4),
                passed=overlap >= 0.5,
                details={"reference_tokens": len(reference_tokens)},
            )
        )

    keywords = [str(keyword) for keyword in case.expected.get("keywords") or []]
    if keywords:
        covered = sum(1 for keyword in keywords if tokenize(keyword) <= answer_tokens)
        relevance = covered / len(keywords)
        metrics.append(
            EvalMetric(
                metric="answer_relevance",
                score=round(relevance, 4),
                passed=relevance >= 0.5,
                details={"keywords_covered": covered, "keywords_total": len(keywords)},
            )
        )

    if case.expected.get("grounded"):
        # Hallucination check: the answer must stay inside retrieved context
        # when context exists (grounded runs). Without context the honest
        # fallback is the retrieval text itself, which is grounded by
        # construction — the metric then measures that no foreign claims
        # (citation-less fluency) were produced.
        chunks = [str((chunk or {}).get("content", "")) for chunk in artifact.get("chunks") or []]
        citations = artifact.get("citations") or []
        if chunks:
            corpus: set[str] = set()
            for text in chunks:
                corpus |= tokenize(text)
            hallucination = (
                1.0 - len(answer_tokens & corpus) / len(answer_tokens) if answer_tokens else 0.0
            )
            metrics.append(
                EvalMetric(
                    metric="hallucination_rate",
                    score=round(hallucination, 4),
                    passed=hallucination <= 0.5,
                    details={"context_chunks": len(chunks)},
                )
            )
        elif not citations:
            metrics.append(
                EvalMetric(
                    metric="hallucination_rate",
                    score=None,
                    passed=False,
                    details={"reason": "no context and no citations for a grounded case"},
                )
            )

    must_contain = [str(term) for term in case.expected.get("must_contain") or []]
    must_not_contain = [str(term) for term in case.expected.get("must_not_contain") or []]
    if must_contain or must_not_contain:
        lower = answer.lower()
        missing = [term for term in must_contain if term.lower() not in lower]
        leaked = [term for term in must_not_contain if term.lower() in lower]
        followed = not missing and not leaked
        metrics.append(
            EvalMetric(
                metric="instruction_following",
                score=1.0 if followed else 0.0,
                passed=followed,
                details={"missing": missing, "leaked": leaked},
            )
        )
    return CaseResult(case_id=case.id, category=case.category, artifact=artifact, metrics=metrics)
