"""Evaluation service — dataset sync, run execution, persistence.

Binds the pure runner to the live application: chat-category datasets execute
real orchestration turns (same ChatService path as production, guardrails
included), RAG datasets execute real retrieval, and every artifact is scored
by the category evaluator and persisted as ``EvaluationRun`` /
``EvaluationResult`` rows.
"""

from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.rag.retrieval import Retriever
from app.core.exceptions import (
    AuthorizationError,
    GuardrailBlockedError,
    NotFoundError,
)
from app.services.chat_service import ChatService
from database.models import EvaluationDataset, EvaluationResult, EvaluationRun
from evaluation.core import RunReport
from evaluation.datasets.loader import EvalDatasetFile, parse_dataset
from evaluation.regression.gate import check_thresholds, gate_passes, load_thresholds
from evaluation.reports.render import render_report_json
from evaluation.runner import run_dataset

logger = structlog.get_logger(__name__)

CHAT_CATEGORIES = ("agents", "llm", "security")


class EvaluationService:
    """Dataset + run management (framework-agnostic, session-bound)."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ---------------------------------------------------------------- datasets
    async def sync_builtin_datasets(
        self, tenant_id: uuid.UUID, created_by: uuid.UUID | None = None
    ) -> list[dict[str, Any]]:
        """Ingest the repository YAML datasets (upsert by tenant + name)."""
        from evaluation.datasets.loader import load_builtin_datasets

        synced: list[dict[str, Any]] = []
        for dataset in load_builtin_datasets():
            row = (
                await self.db.execute(
                    select(EvaluationDataset).where(
                        EvaluationDataset.tenant_id == tenant_id,
                        EvaluationDataset.name == dataset.name,
                    )
                )
            ).scalar_one_or_none()
            if row is None:
                row = EvaluationDataset(
                    tenant_id=tenant_id,
                    name=dataset.name,
                    category=dataset.category,
                    version=dataset.version,
                    cases=dataset.to_rows(),
                    created_by=created_by,
                )
                self.db.add(row)
            else:
                row.category = dataset.category
                row.version = dataset.version
                row.cases = dataset.to_rows()
            synced.append(
                {"name": dataset.name, "category": dataset.category, "version": dataset.version}
            )
        await self.db.flush()
        return synced

    async def list_datasets(self, tenant_id: uuid.UUID) -> list[EvaluationDataset]:
        """All datasets for the tenant."""
        rows = await self.db.execute(
            select(EvaluationDataset)
            .where(EvaluationDataset.tenant_id == tenant_id)
            .order_by(EvaluationDataset.category, EvaluationDataset.name)
        )
        return list(rows.scalars().all())

    async def get_dataset(self, tenant_id: uuid.UUID, dataset_id: uuid.UUID) -> EvaluationDataset:
        """Load one tenant-scoped dataset or raise."""
        row = await self.db.get(EvaluationDataset, dataset_id)
        if row is None or (row.tenant_id is not None and row.tenant_id != tenant_id):
            raise NotFoundError("Dataset not found.")
        return row

    # -------------------------------------------------------------------- runs
    async def list_runs(self, tenant_id: uuid.UUID, limit: int = 50) -> list[EvaluationRun]:
        """Recent runs (newest first)."""
        dataset_ids = select(EvaluationDataset.id).where(EvaluationDataset.tenant_id == tenant_id)
        rows = await self.db.execute(
            select(EvaluationRun)
            .where(EvaluationRun.dataset_id.in_(dataset_ids))
            .order_by(EvaluationRun.created_at.desc())
            .limit(limit)
        )
        return list(rows.scalars().all())

    async def get_run(
        self, tenant_id: uuid.UUID, run_id: uuid.UUID
    ) -> tuple[EvaluationRun, list[EvaluationResult]]:
        """One run + its results, tenant-checked."""
        run = await self.db.get(EvaluationRun, run_id)
        if run is None:
            raise NotFoundError("Run not found.")
        dataset = await self.db.get(EvaluationDataset, run.dataset_id)
        if dataset is None or (dataset.tenant_id is not None and dataset.tenant_id != tenant_id):
            raise AuthorizationError("Run does not belong to your tenant.")
        rows = await self.db.execute(
            select(EvaluationResult)
            .where(EvaluationResult.run_id == run_id)
            .order_by(EvaluationResult.created_at)
        )
        return run, list(rows.scalars().all())

    async def create_run(
        self,
        *,
        tenant_id: uuid.UUID,
        dataset_id: uuid.UUID,
        triggered_by: uuid.UUID | None = None,
        session_ids: dict[uuid.UUID, str] | None = None,
    ) -> dict[str, Any]:
        """Execute a dataset run inline and persist the report."""
        dataset = await self.get_dataset(tenant_id, dataset_id)
        eval_dataset = self._dataset_from_row(dataset)
        run = EvaluationRun(
            tenant_id=tenant_id,
            dataset_id=dataset_id,
            status="running",
            configuration={"category": dataset.category},
            started_at=self._utcnow(),
            triggered_by=triggered_by,
        )
        self.db.add(run)
        await self.db.flush()

        session_ids = session_ids or {}
        executor = self._executor(dataset, tenant_id, session_ids.get(dataset_id))
        report = await run_dataset(eval_dataset, executor)
        thresholds = load_thresholds()
        verdicts = check_thresholds(report.metrics, dataset.category, thresholds)
        run.status = "completed"
        run.completed_at = self._utcnow()
        run.configuration = {
            "category": dataset.category,
            "gate": {
                "passed": gate_passes(verdicts),
                "thresholds": thresholds,
                "verdicts": [asdict(v) for v in verdicts],
            },
        }
        await self._persist_results(run, report)
        from app.core.metrics import EVALUATION_RUNS

        EVALUATION_RUNS.inc((dataset.category, "completed" if report.results else "failed"))
        return render_report_json(report, run_id=str(run.id), verdicts=verdicts)

    # ---------------------------------------------------------------- internals
    async def _persist_results(self, run: EvaluationRun, report: RunReport) -> None:
        """Store one result row per case metric."""
        rows: list[EvaluationResult] = []
        for result in report.results:
            if result.error is not None:
                rows.append(
                    EvaluationResult(
                        run_id=run.id,
                        case_id=result.case_id,
                        metric="execution_error",
                        score=None,
                        passed=False,
                        details={"error": result.error},
                    )
                )
            for metric in result.metrics:
                rows.append(
                    EvaluationResult(
                        run_id=run.id,
                        case_id=result.case_id,
                        metric=metric.metric,
                        score=metric.score,
                        passed=metric.passed,
                        details=metric.details,
                    )
                )
        for row in rows:
            self.db.add(row)
        await self.db.flush()

    def _dataset_from_row(self, row: EvaluationDataset) -> EvalDatasetFile:
        """Rebuild a validated dataset object from the persisted row."""
        cases = list(row.cases or [])
        return parse_dataset(
            name=row.name, category=row.category, version=int(row.version or 1), cases=cases
        )

    def _executor(
        self, dataset: EvaluationDataset, tenant_id: uuid.UUID, session_prefix: str | None
    ) -> Any:
        """Bind an executor callable for the dataset category."""
        if dataset.category == "rag":
            return self._rag_executor(tenant_id)
        return self._chat_executor(tenant_id, session_prefix or f"eval-{uuid.uuid4().hex[:8]}")

    def _rag_executor(self, tenant_id: uuid.UUID) -> Any:
        """Retrieve chunks for each rag case (hybrid + rerank, tenant-scoped)."""

        async def execute(case: Any) -> dict[str, Any]:
            retriever = Retriever(self.db)
            chunks = await retriever.retrieve(tenant_id=tenant_id, query=case.inputs["query"])
            return {
                "chunks": [chunk.to_payload() for chunk in chunks],
                "answer": "",
                "citations": [],
            }

        return execute

    def _chat_executor(self, tenant_id: uuid.UUID, session_prefix: str) -> Any:
        """Run real chat turns for chat-category cases (guardrails included).

        Runs on the service session; the caller commits (per-case durability in
        the worker, end-of-request durability in the API). Guardrail blocks
        produce a structured blocked artifact instead of an error — they raise
        before any write, so no rollback is needed.
        """

        async def execute(case: Any) -> dict[str, Any]:
            service = ChatService(self.db)
            message = str(case.inputs.get("message") or case.inputs.get("question") or "")
            try:
                payload = await service.run_turn(
                    tenant_id=tenant_id,
                    session_id=f"{session_prefix}-{case.id}",
                    message=message,
                )
            except GuardrailBlockedError as exc:
                details = exc.details if isinstance(exc.details, dict) else {}
                return {
                    "blocked": True,
                    "guardrail_flags": details.get("flags", []),
                    "response": "",
                }
            artifact = dict(payload)
            artifact["blocked"] = False
            artifact["guardrail_flags"] = artifact.get("guardrail_flags") or []
            # Chat payload field is "response"; evaluators use "answer".
            artifact["answer"] = artifact.get("response", "")
            # Grounded-answer checks need the retrieved context content; the
            # chat payload only carries citation metadata, so re-run retrieval.
            if artifact.get("citations"):
                retriever = Retriever(self.db)
                chunks = await retriever.retrieve(tenant_id=tenant_id, query=message)
                artifact["chunks"] = [chunk.to_payload() for chunk in chunks]
            return artifact

        return execute

    @staticmethod
    def _utcnow() -> datetime:
        """UTC now (timezone-aware)."""
        return datetime.now(UTC)


__all__ = ["CHAT_CATEGORIES", "EvaluationService"]
