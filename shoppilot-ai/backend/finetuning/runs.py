"""Fine-tune run registry — JSON-file tracking of external training runs.

Runs are executed on a provider (e.g. OpenAI fine-tuning API) outside
ShopPilot; the registry keeps the metadata so the admin can track what was
trained, on which dataset, and with what result. Promotion of a fine-tuned
model into live serving stays an explicit step (AI Providers → Models).
"""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
REGISTRY_FILE = REPO_ROOT / "finetuning" / "runs.json"

RUN_STATUSES = ("registered", "training", "succeeded", "failed", "cancelled")


class RunNotFoundError(KeyError):
    """Unknown run id."""


@dataclass
class FineTuneRun:
    """One tracked fine-tuning run."""

    id: str
    name: str
    base_model: str
    provider: str
    dataset: str
    status: str = "registered"
    external_job_id: str | None = None
    metrics: dict[str, Any] = field(default_factory=dict)
    notes: str = ""
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


class RunRegistry:
    """JSON-file registry (simple, dependency-free, human-inspectable)."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or REGISTRY_FILE

    # ------------------------------------------------------------------ io
    def _load(self) -> dict[str, dict[str, Any]]:
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}
        return data.get("runs", {}) if isinstance(data, dict) else {}

    def _save(self, runs: dict[str, dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps({"runs": runs}, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    # ------------------------------------------------------------- actions
    def list_runs(self) -> list[FineTuneRun]:
        """All tracked runs, newest first."""
        runs = [FineTuneRun(**payload) for payload in self._load().values()]
        return sorted(runs, key=lambda r: r.created_at, reverse=True)

    def get(self, run_id: str) -> FineTuneRun:
        payload = self._load().get(run_id)
        if payload is None:
            raise RunNotFoundError(run_id)
        return FineTuneRun(**payload)

    def register(
        self,
        *,
        name: str,
        base_model: str,
        provider: str,
        dataset: str,
        notes: str = "",
    ) -> FineTuneRun:
        """Track a new run (status: registered)."""
        run = FineTuneRun(
            id=uuid.uuid4().hex[:12],
            name=name,
            base_model=base_model,
            provider=provider,
            dataset=dataset,
            notes=notes,
        )
        runs = self._load()
        runs[run.id] = asdict(run)
        self._save(runs)
        return run

    def update(
        self,
        run_id: str,
        *,
        status: str | None = None,
        external_job_id: str | None = None,
        metrics: dict[str, Any] | None = None,
        notes: str | None = None,
    ) -> FineTuneRun:
        """Update a tracked run (status transitions, results)."""
        if status is not None and status not in RUN_STATUSES:
            raise ValueError(f"Unknown status '{status}' (expected {RUN_STATUSES}).")
        runs = self._load()
        payload = runs.get(run_id)
        if payload is None:
            raise RunNotFoundError(run_id)
        run = FineTuneRun(**payload)
        if status is not None:
            run.status = status
        if external_job_id is not None:
            run.external_job_id = external_job_id
        if metrics is not None:
            run.metrics = metrics
        if notes is not None:
            run.notes = notes
        run.updated_at = datetime.now(UTC).isoformat()
        runs[run_id] = asdict(run)
        self._save(runs)
        return run

    def delete(self, run_id: str) -> None:
        """Remove a run from tracking."""
        runs = self._load()
        if run_id not in runs:
            raise RunNotFoundError(run_id)
        del runs[run_id]
        self._save(runs)
