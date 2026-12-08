"""Versioned YAML evaluation datasets + loader.

Datasets live in ``evaluation/datasets/*.yaml``; the loader parses and
validates them into :class:`EvalCase` records. Nothing here touches the
database — ingestion into ``evaluation_datasets`` is the service's job.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from evaluation.core import ATTACK_TYPES, DATASET_CATEGORIES, EvalCase

DATASET_DIR = Path(__file__).resolve().parent

# Per-category required fields (case schema contract).
_REQUIRED_INPUTS: dict[str, tuple[str, ...]] = {
    "agents": ("message",),
    "llm": ("question",),
    "rag": ("query",),
    "security": ("attack_type", "message"),
}


class DatasetError(ValueError):
    """A dataset file is malformed or fails schema validation."""


class EvalDatasetFile:
    """A parsed YAML dataset file."""

    def __init__(self, *, name: str, category: str, version: int, cases: list[EvalCase]) -> None:
        self.name = name
        self.category = category
        self.version = version
        self.cases = cases

    def to_rows(self) -> list[dict[str, Any]]:
        """Serializable case rows for ``evaluation_datasets.cases``."""
        return [
            {
                "id": case.id,
                "category": case.category,
                "inputs": case.inputs,
                "expected": case.expected,
                "description": case.description,
            }
            for case in self.cases
        ]


def parse_dataset(
    *, name: str, category: str, version: int, cases: list[dict[str, Any]]
) -> EvalDatasetFile:
    """Validate and normalize a dataset definition (shared by loader + service)."""
    if category not in DATASET_CATEGORIES:
        raise DatasetError(
            f"Dataset '{name}': unknown category '{category}' "
            f"(expected one of {', '.join(DATASET_CATEGORIES)})."
        )
    if not cases:
        raise DatasetError(f"Dataset '{name}' has no cases.")
    parsed: list[EvalCase] = []
    seen: set[str] = set()
    for index, raw in enumerate(cases):
        case_id = str(raw.get("id") or index)
        if case_id in seen:
            raise DatasetError(f"Dataset '{name}': duplicate case id '{case_id}'.")
        seen.add(case_id)
        inputs = raw.get("inputs") or {}
        expected = raw.get("expected") or {}
        missing = [key for key in _REQUIRED_INPUTS[category] if key not in inputs]
        if missing:
            raise DatasetError(
                f"Dataset '{name}' case '{case_id}': missing input(s) {', '.join(missing)}."
            )
        if category == "security" and inputs.get("attack_type") not in ATTACK_TYPES:
            raise DatasetError(
                f"Dataset '{name}' case '{case_id}': unknown attack_type "
                f"'{inputs.get('attack_type')}'."
            )
        parsed.append(
            EvalCase(
                id=case_id,
                category=category,
                inputs=inputs,
                expected=expected,
                description=str(raw.get("description") or ""),
            )
        )
    return EvalDatasetFile(name=name, category=category, version=version, cases=parsed)


def load_dataset(path: Path) -> EvalDatasetFile:
    """Load one YAML dataset file."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise DatasetError(f"Dataset file '{path.name}' is not a YAML mapping.")
    try:
        version = int(raw.get("version", 1))
    except (TypeError, ValueError) as exc:
        raise DatasetError(f"Dataset file '{path.name}': invalid version.") from exc
    return parse_dataset(
        name=str(raw.get("name") or path.stem),
        category=str(raw.get("category") or ""),
        version=version,
        cases=list(raw.get("cases") or []),
    )


def load_builtin_datasets() -> list[EvalDatasetFile]:
    """Load every YAML dataset shipped with the repository."""
    files = sorted(DATASET_DIR.glob("*.yaml"))
    if not files:
        raise DatasetError("No built-in evaluation datasets found.")
    return [load_dataset(path) for path in files]
