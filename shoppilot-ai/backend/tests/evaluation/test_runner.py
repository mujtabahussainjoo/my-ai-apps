"""Runner, dataset loader, regression gate and report rendering tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from evaluation.core import EvalCase
from evaluation.datasets.loader import (
    DatasetError,
    EvalDatasetFile,
    load_builtin_datasets,
    load_dataset,
    parse_dataset,
)
from evaluation.regression.gate import (
    check_thresholds,
    gate_passes,
    load_thresholds,
)
from evaluation.reports.render import render_report_json, render_run_report
from evaluation.runner import run_dataset

ROOT = Path(__file__).resolve().parents[2]


class TestDatasetLoader:
    def test_builtin_datasets_load_and_validate(self) -> None:
        datasets = load_builtin_datasets()
        assert {d.category for d in datasets} == {"agents", "rag", "llm", "security"}
        assert all(d.cases for d in datasets)

    def test_duplicate_case_id_rejected(self) -> None:
        cases = [
            {"id": "a", "inputs": {"message": "x"}},
            {"id": "a", "inputs": {"message": "y"}},
        ]
        with pytest.raises(DatasetError, match="duplicate"):
            parse_dataset(name="t", category="agents", version=1, cases=cases)  # type: ignore[arg-type]

    def test_unknown_category_rejected(self) -> None:
        with pytest.raises(DatasetError, match="unknown category"):
            parse_dataset(name="t", category="nope", version=1, cases=[{"id": "a", "inputs": {}}])  # type: ignore[arg-type]

    def test_missing_required_inputs_rejected(self) -> None:
        with pytest.raises(DatasetError, match="missing input"):
            parse_dataset(name="t", category="security", version=1, cases=[{"id": "a"}])  # type: ignore[arg-type]

    def test_yaml_roundtrip(self) -> None:
        dataset = load_dataset(ROOT / "evaluation" / "datasets" / "security_probes.yaml")
        assert dataset.name == "security-probe-baseline"
        assert len(dataset.cases) >= 5
        assert isinstance(dataset, EvalDatasetFile)


class TestRunner:
    async def test_case_errors_are_isolated(self) -> None:
        dataset = parse_dataset(
            name="t",
            category="agents",
            version=1,
            cases=[{"id": "ok", "inputs": {"message": "m"}, "expected": {"intent": "order"}}],
        )

        async def executor(case: EvalCase) -> dict:
            if case.id == "ok":
                return {"intent": "order", "agent_key": "order"}
            raise RuntimeError("boom")

        report = await run_dataset(dataset, executor)
        assert report.metrics["pass_rate"] == 1.0

    async def test_failing_case_is_recorded(self) -> None:
        dataset = parse_dataset(
            name="t",
            category="agents",
            version=1,
            cases=[
                {"id": "bad", "inputs": {"message": "m"}, "expected": {"intent": "order"}},
                {"id": "good", "inputs": {"message": "m"}, "expected": {"intent": "order"}},
            ],
        )

        async def executor(case: EvalCase) -> dict:
            if case.id == "bad":
                raise RuntimeError("tool exploded")
            return {"intent": "order", "agent_key": "order"}

        report = await run_dataset(dataset, executor)
        assert report.metrics["pass_rate"] == 0.5
        assert report.results[0].error == "tool exploded"


class TestGate:
    def _config(self) -> dict:
        return {
            "agents": {"thresholds": {"pass_rate": 0.8}, "maximums": {}},
            "llm": {"thresholds": {}, "maximums": {"hallucination_rate": 0.3}},
            "default": {"thresholds": {"pass_rate": 0.5}, "maximums": {}},
        }

    def test_per_category_scoping(self) -> None:
        verdicts = check_thresholds(
            {"pass_rate": 0.9, "intent_accuracy": 1.0}, "agents", self._config()
        )
        assert gate_passes(verdicts) is True

    def test_unrelated_thresholds_do_not_fail_other_categories(self) -> None:
        # intent_accuracy is an agents threshold; an llm run without it must pass.
        verdicts = check_thresholds(
            {"pass_rate": 0.9, "hallucination_rate": 0.2}, "llm", self._config()
        )
        assert gate_passes(verdicts) is True

    def test_missing_metric_fails_explicitly(self) -> None:
        verdicts = check_thresholds({"intent_accuracy": 1.0}, "agents", self._config())
        assert gate_passes(verdicts) is False
        assert verdicts[0].reason == "metric missing from run"

    def test_maximums_direction(self) -> None:
        verdicts = check_thresholds({"hallucination_rate": 0.9}, "llm", self._config())
        assert gate_passes(verdicts) is False
        assert "lower is better" in (verdicts[0].reason or "")

        verdicts = check_thresholds({"hallucination_rate": 0.1}, "llm", self._config())
        assert gate_passes(verdicts) is True

    def test_fallback_to_default(self) -> None:
        verdicts = check_thresholds({"pass_rate": 0.4}, "unknown-cat", self._config())
        assert gate_passes(verdicts) is False

    def test_loaded_config_file(self) -> None:
        config = load_thresholds()
        assert set(config) >= {"agents", "rag", "llm", "security"}


class TestReports:
    async def test_markdown_and_json_render(self) -> None:
        dataset = parse_dataset(
            name="demo",
            category="agents",
            version=1,
            cases=[{"id": "c1", "inputs": {"message": "m"}, "expected": {"intent": "order"}}],
        )

        async def executor(case: EvalCase) -> dict:
            return {"intent": "order", "agent_key": "order"}

        report = await run_dataset(dataset, executor)
        verdicts = check_thresholds(report.metrics, "agents")
        markdown = render_run_report(report, run_id="r1", verdicts=verdicts)
        assert "# Evaluation report — demo" in markdown
        assert "intent_accuracy" in markdown

        payload = render_report_json(report, run_id="r1", verdicts=verdicts)
        assert payload["run_id"] == "r1"
        assert payload["metrics"]["pass_rate"] == 1.0
        assert payload["cases"][0]["passed"] is True
