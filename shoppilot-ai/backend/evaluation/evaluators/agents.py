"""Agent evaluators — intent accuracy, routing accuracy, tool selection."""

from __future__ import annotations

from typing import Any

from evaluation.core import CaseResult, EvalCase, EvalMetric


def evaluate(case: EvalCase, artifact: dict[str, Any]) -> CaseResult:
    """Evaluate an orchestration turn (graph state artifact) against expectations."""
    metrics: list[EvalMetric] = []

    expected_intent = case.expected.get("intent")
    if expected_intent:
        actual_intent = artifact.get("intent")
        metrics.append(
            EvalMetric(
                metric="intent_accuracy",
                score=1.0 if actual_intent == expected_intent else 0.0,
                passed=actual_intent == expected_intent,
                details={"expected": expected_intent, "actual": actual_intent},
            )
        )

    expected_agent = case.expected.get("agent")
    if expected_agent:
        actual_agent = artifact.get("agent_key")
        metrics.append(
            EvalMetric(
                metric="routing_accuracy",
                score=1.0 if actual_agent == expected_agent else 0.0,
                passed=actual_agent == expected_agent,
                details={"expected": expected_agent, "actual": actual_agent},
            )
        )

    expected_tools = [str(tool) for tool in case.expected.get("tools") or []]
    if expected_tools:
        executed = {
            str((run or {}).get("tool"))
            for run in artifact.get("tool_results") or []
            if (run or {}).get("tool")
        }
        hits = sum(1 for tool in expected_tools if tool in executed)
        precision = hits / len(expected_tools)
        metrics.append(
            EvalMetric(
                metric="tool_selection_accuracy",
                score=round(precision, 4),
                passed=precision >= 1.0,
                details={"expected": expected_tools, "executed": sorted(executed)},
            )
        )

    if case.expected.get("escalated") is not None:
        escalated = bool(artifact.get("escalated"))
        wanted = bool(case.expected["escalated"])
        metrics.append(
            EvalMetric(
                metric="workflow_completion",
                score=1.0 if escalated == wanted else 0.0,
                passed=escalated == wanted,
                details={"expected_escalated": wanted, "actual": escalated},
            )
        )
    return CaseResult(case_id=case.id, category=case.category, artifact=artifact, metrics=metrics)
