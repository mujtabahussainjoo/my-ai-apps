"""JSONL dataset export for provider fine-tuning (chat format).

Output records follow the OpenAI fine-tune chat schema::

    {"messages": [{"role": "system", "content": ...},
                  {"role": "user", "content": ...},
                  {"role": "assistant", "content": ...}]}

Sources (tenant-scoped, never cross-tenant):
- persisted conversations (customer → user, assistant → assistant),
  filtered to completed exchanges,
- optional policy pairs from evaluation fixtures (deterministic corpus).

A final redaction pass strips secret-shaped content (defense in depth —
PII was already masked at ingestion).
"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import Conversation, ConversationMessage

REPO_ROOT = Path(__file__).resolve().parents[2]
EXPORT_DIR = REPO_ROOT / "finetuning" / "export"

_SECRET_RE = re.compile(
    r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{16,}\b"
    r"|\bAKIA[0-9A-Z]{16}\b"
    r"|\bBearer\s+[A-Za-z0-9_-]{20,}\b"
    r"|\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"
    r"|-----BEGIN (?:RSA |EC )?PRIVATE KEY-----"
)

SYSTEM_PROMPT = (
    "You are a professional e-commerce customer-support assistant. "
    "Answer using only catalog/order/policy facts you are given; never "
    "invent SKUs, prices, stock or delivery dates."
)


def redact_text(text: str) -> str:
    """Replace secret-shaped content (belt-and-braces over guardrails)."""
    return _SECRET_RE.sub("[REDACTED]", text)


@dataclass
class ExportResult:
    """Outcome of one dataset export."""

    path: str
    records: int
    skipped_incomplete: int
    created_at: str
    sources: list[str] = field(default_factory=list)


class DatasetExporter:
    """Export fine-tune JSONL datasets for a tenant."""

    def __init__(self, db: AsyncSession, export_dir: Path | None = None) -> None:
        self.db = db
        self.export_dir = export_dir or EXPORT_DIR

    async def export_conversations(
        self,
        *,
        tenant_id: uuid.UUID,
        limit: int = 200,
        include_policy_corpus: bool = True,
    ) -> ExportResult:
        """Export the latest conversations as fine-tune records."""
        rows = (
            await self.db.execute(
                select(ConversationMessage, Conversation)
                .join(Conversation, ConversationMessage.conversation_id == Conversation.id)
                .where(
                    Conversation.tenant_id == tenant_id,
                    Conversation.deleted_at.is_(None),
                )
                .order_by(ConversationMessage.created_at.desc())
                .limit(limit * 10)
            )
        ).all()

        by_conversation: dict[uuid.UUID, list[ConversationMessage]] = {}
        for message, _conversation in rows:
            by_conversation.setdefault(message.conversation_id, []).append(message)

        records: list[dict[str, Any]] = []
        skipped = 0
        for messages in by_conversation.values():
            ordered = list(reversed(messages))  # oldest first
            turns: list[tuple[str, str]] = []
            pending_user: str | None = None
            for message in ordered:
                if message.role == "customer":
                    pending_user = message.content
                elif message.role == "assistant" and pending_user:
                    turns.append((pending_user, message.content))
                    pending_user = None
            if not turns:
                skipped += 1
                continue
            for user, assistant in turns[:limit]:
                if not user.strip() or not assistant.strip():
                    skipped += 1
                    continue
                records.append(
                    {
                        "messages": [
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": redact_text(user)},
                            {"role": "assistant", "content": redact_text(assistant)},
                        ]
                    }
                )
                if len(records) >= limit:
                    break
            if len(records) >= limit:
                break

        sources = ["conversations"]
        if include_policy_corpus:
            records.extend(self._policy_records())
            sources.append("policy_corpus")

        self.export_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        path = self.export_dir / f"finetune-{tenant_id.hex[:8]}-{stamp}.jsonl"
        path.write_text(
            "\n".join(json.dumps(record, ensure_ascii=False) for record in records) + "\n",
            encoding="utf-8",
        )
        return ExportResult(
            path=str(path.relative_to(REPO_ROOT)),
            records=len(records),
            skipped_incomplete=skipped,
            created_at=datetime.now(UTC).isoformat(),
            sources=sources,
        )

    @staticmethod
    def _policy_records() -> list[dict[str, Any]]:
        """Deterministic policy Q&A pairs from the fixture corpus."""
        corpus = Path(__file__).resolve().parents[1] / "evaluation" / "fixtures" / "corpus"
        questions = {
            "shipping_policy.md": "How long does shipping take?",
            "returns_policy.md": "What is your refund policy?",
            "warranty_policy.md": "What does the warranty cover?",
        }
        records: list[dict[str, Any]] = []
        for filename, question in questions.items():
            doc = corpus / filename
            if doc.exists():
                records.append(
                    {
                        "messages": [
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": question},
                            {
                                "role": "assistant",
                                "content": doc.read_text(encoding="utf-8").strip(),
                            },
                        ]
                    }
                )
        return records
