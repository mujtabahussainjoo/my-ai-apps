"""Evaluator registry — category → evaluator mapping (extension point)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from evaluation.core import CaseResult, EvalCase
from evaluation.evaluators import agents, llm_eval, rag, security

Evaluator = Callable[[EvalCase, dict[str, Any]], CaseResult]

EVALUATORS: dict[str, Evaluator] = {
    "rag": rag.evaluate,
    "llm": llm_eval.evaluate,
    "agents": agents.evaluate,
    "security": security.evaluate,
}


def get_evaluator(category: str) -> Evaluator:
    """Resolve the evaluator for a dataset category."""
    evaluator = EVALUATORS.get(category)
    if evaluator is None:
        raise ValueError(f"No evaluator registered for category '{category}'.")
    return evaluator


def register_evaluator(category: str, evaluator: Evaluator) -> None:
    """Register a custom evaluator (extension point for new categories)."""
    EVALUATORS[category] = evaluator
