"""Guardrail policy enforcement — tenant-configurable, versioned policies.

Loads the effective policy (DB ``guardrail_policies`` → YAML default) and
exposes the input/output pipelines to the chat service. Verdicts are recorded
as conversation guardrail flags.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import structlog
import yaml
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.guardrails.base import GuardrailVerdict
from app.ai.guardrails.input_guardrails import run_input_guardrails
from app.ai.guardrails.output_guardrails import run_output_guardrails
from database.models import GuardrailPolicy

logger = structlog.get_logger(__name__)

DEFAULT_POLICY_PATH = (
    Path(__file__).resolve().parents[4] / "config" / "guardrails" / "default_policies.yaml"
)


def load_default_policy() -> dict[str, Any]:
    """Load the shipped default policy (config/guardrails)."""
    try:
        with DEFAULT_POLICY_PATH.open(encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
        return data if isinstance(data, dict) else {}
    except OSError:
        logger.warning("guardrails.default_policy_missing", path=str(DEFAULT_POLICY_PATH))
        return {}


class GuardrailPolicyService:
    """Resolves and applies guardrail policies per tenant."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def effective_policy(self, tenant_id: uuid.UUID | None) -> dict[str, Any]:
        """Tenant's active policy merged over the shipped defaults."""
        defaults = load_default_policy()
        if tenant_id is None:
            return defaults
        policy_row = (
            await self.db.execute(
                select(GuardrailPolicy)
                .where(
                    GuardrailPolicy.tenant_id == tenant_id,
                    GuardrailPolicy.is_active.is_(True),
                    GuardrailPolicy.deleted_at.is_(None),
                )
                .order_by(GuardrailPolicy.created_at.desc())
            )
        ).scalar_one_or_none()
        if policy_row is None:
            return defaults
        merged = {**defaults, **(policy_row.rules or {})}
        return merged

    async def check_input(self, tenant_id: uuid.UUID | None, content: str) -> GuardrailVerdict:
        """Run the input pipeline with the tenant's policy knobs."""
        policy = await self.effective_policy(tenant_id)
        input_policy = policy.get("input", {}) or {}
        max_chars = int(input_policy.get("max_input_chars", 4000))
        verdict = run_input_guardrails(content, max_chars=max_chars)
        logger.info(
            "guardrails.input",
            tenant_id=str(tenant_id) if tenant_id else None,
            passed=verdict.passed,
            flags=verdict.flags,
        )
        return verdict

    async def check_output(
        self, tenant_id: uuid.UUID | None, content: str, *, context: str | None = None
    ) -> GuardrailVerdict:
        """Run the output pipeline with the tenant's policy knobs."""
        policy = await self.effective_policy(tenant_id)
        _ = policy  # output knobs (e.g. thresholds) scale with the pipeline later
        verdict = run_output_guardrails(content, context=context)
        logger.info(
            "guardrails.output",
            tenant_id=str(tenant_id) if tenant_id else None,
            passed=verdict.passed,
            flags=verdict.flags,
        )
        return verdict
