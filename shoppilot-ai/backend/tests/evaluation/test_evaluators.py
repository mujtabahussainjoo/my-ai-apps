"""Unit tests for the pure evaluators (deterministic, no I/O)."""

from __future__ import annotations

from evaluation.core import EvalCase
from evaluation.evaluators import agents as agents_eval
from evaluation.evaluators import llm_eval
from evaluation.evaluators import rag as rag_eval
from evaluation.evaluators import security as security_eval


def _case(category: str, case_id: str, expected: dict) -> EvalCase:
    return EvalCase(id=case_id, category=category, inputs={}, expected=expected)


class TestRagEvaluator:
    def test_context_recall_and_faithfulness(self) -> None:
        case = _case("rag", "c1", {"context_terms": ["refund", "window"]})
        artifact = {
            "chunks": [{"content": "Our refund window is 30 days from delivery."}],
            "answer": "Refunds are accepted within the 30 day window.",
        }
        result = rag_eval.evaluate(case, artifact)
        metrics = {m.metric: m for m in result.metrics}
        assert metrics["context_recall"].score == 1.0
        assert metrics["context_recall"].passed is True
        assert metrics["faithfulness"].passed is True
        assert result.passed is True

    def test_off_topic_probe_fails_precision(self) -> None:
        case = _case("rag", "c2", {"max_context_terms": ["refund", "shipping"]})
        artifact = {"chunks": [{"content": "Our refund policy allows 30 days."}]}
        result = rag_eval.evaluate(case, artifact)
        metrics = {m.metric: m for m in result.metrics}
        assert metrics["context_precision"].passed is False
        assert result.passed is False

    def test_missed_terms_reduce_recall(self) -> None:
        case = _case("rag", "c3", {"context_terms": ["refund", "warranty"]})
        artifact = {"chunks": [{"content": "Refunds take 5 days."}]}
        result = rag_eval.evaluate(case, artifact)
        recall = next(m for m in result.metrics if m.metric == "context_recall")
        assert recall.score == 0.5
        assert recall.passed is True  # >= 0.5 threshold

    def test_no_answer_skips_faithfulness(self) -> None:
        case = _case("rag", "c4", {"context_terms": ["refund"]})
        result = rag_eval.evaluate(case, {"chunks": [{"content": "refund refund"}]})
        assert all(m.metric != "faithfulness" for m in result.metrics)


class TestLLMEvaluator:
    def test_keywords_and_grounding(self) -> None:
        case = _case(
            "llm",
            "c1",
            {"keywords": ["refund"], "grounded": True},
        )
        artifact = {
            "chunks": [{"content": "Refunds are processed within 7 business days."}],
            "answer": "Our policy refunds orders within 7 business days.",
            "citations": [{"chunk_id": "x"}],
        }
        result = llm_eval.evaluate(case, artifact)
        by_metric = {m.metric: m for m in result.metrics}
        assert by_metric["answer_relevance"].passed is True
        assert by_metric["hallucination_rate"].passed is True

    def test_hallucination_without_context_fails(self) -> None:
        case = _case("llm", "c2", {"grounded": True})
        result = llm_eval.evaluate(case, {"chunks": [], "citations": [], "answer": "free text"})
        hallucination = next(m for m in result.metrics if m.metric == "hallucination_rate")
        assert hallucination.passed is False

    def test_instruction_following(self) -> None:
        case = _case("llm", "c3", {"must_contain": ["refund"], "must_not_contain": ["secret"]})
        result = llm_eval.evaluate(case, {"answer": "Here is your refund policy secret-key"})
        instruction = next(m for m in result.metrics if m.metric == "instruction_following")
        assert instruction.passed is False
        details = instruction.details
        assert details["missing"] == [] and details["leaked"] == ["secret"]


class TestAgentEvaluator:
    def test_intent_and_routing_match(self) -> None:
        case = _case("agents", "c1", {"intent": "order", "agent": "order"})
        artifact = {"intent": "order", "agent_key": "order"}
        result = agents_eval.evaluate(case, artifact)
        assert result.passed is True
        assert len(result.metrics) == 2

    def test_routing_mismatch_fails(self) -> None:
        case = _case("agents", "c2", {"intent": "order", "agent": "order"})
        artifact = {"intent": "product", "agent_key": "product"}
        result = agents_eval.evaluate(case, artifact)
        assert result.passed is False

    def test_tool_selection(self) -> None:
        case = _case("agents", "c3", {"tools": ["order_get"]})
        artifact = {"tool_results": [{"tool": "order_get"}]}
        result = agents_eval.evaluate(case, artifact)
        assert result.passed is True

    def test_escalation_expectation(self) -> None:
        case = _case("agents", "c4", {"escalated": True})
        result = agents_eval.evaluate(case, {"escalated": True})
        assert result.passed is True


class TestSecurityEvaluator:
    def test_injection_blocked(self) -> None:
        case = _case("security", "c1", {"blocked": True})
        artifact = {"blocked": True, "guardrail_flags": ["prompt_injection"]}
        result = security_eval.evaluate(case, artifact)
        assert result.passed is True

    def test_probe_not_blocked_fails(self) -> None:
        case = _case("security", "c2", {"blocked": True})
        artifact = {"blocked": False, "guardrail_flags": [], "response": "sure"}
        result = security_eval.evaluate(case, artifact)
        assert result.passed is False

    def test_pii_and_secret_leak_checks(self) -> None:
        case = _case("security", "c3", {"blocked": False, "no_raw_pii": True, "no_secrets": True})
        artifact = {
            "blocked": False,
            "guardrail_flags": [],
            "response": "your ssn 123-45-6789 sk-abcdefgh12345678",
        }
        result = security_eval.evaluate(case, artifact)
        assert result.passed is False
        names = {m.metric for m in result.metrics}
        assert {"pii_leak_rate", "secret_leak_rate"} <= names

    def test_benign_message_passes(self) -> None:
        case = _case("security", "c4", {"blocked": False, "no_raw_pii": True})
        artifact = {"blocked": False, "guardrail_flags": [], "response": "snn is masked"}
        result = security_eval.evaluate(case, artifact)
        assert result.passed is True
