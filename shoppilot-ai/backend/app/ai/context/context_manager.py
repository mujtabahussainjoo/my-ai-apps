"""Context manager — conversation history within a token budget.

Avoids sending the complete history every turn: keeps the most recent
messages that fit the model's budget, persisting summaries for long
conversations (summarizer upgrades in later phases; Phase 4 stores the
summary row).
"""

from __future__ import annotations

import uuid

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.context.token_manager import estimate_messages_tokens, estimate_tokens
from database.models import (
    Conversation,
    ConversationMessage,
    ConversationSummary,
)

logger = structlog.get_logger(__name__)

DEFAULT_CONTEXT_TOKEN_BUDGET = 6000
RESERVED_FOR_RESPONSE = 1024


class ContextManager:
    """Assembles per-turn LLM context from stored conversation data."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def build_context(
        self,
        conversation: Conversation,
        *,
        context_window: int | None = None,
    ) -> list[dict[str, str]]:
        """Recent messages within the token budget, oldest-first.

        Long conversations get a leading synthetic summary message instead of
        the full history.
        """
        budget = self._budget(context_window)
        rows = await self._load_messages(conversation.id)
        history = [{"role": m.role, "content": m.content} for m in rows]
        if estimate_messages_tokens(history) <= budget:
            return history

        # Split: keep newest messages that fit, summarize the older part.
        kept: list[dict[str, str]] = []
        remaining = budget
        for message in reversed(history):
            cost = estimate_tokens(message["content"])
            if remaining - cost < 0:
                break
            kept.append(message)
            remaining -= cost
        kept.reverse()
        older = history[: len(history) - len(kept)]
        if older:
            summary = await self._summarize_older(conversation, older)
            kept = [{"role": "system", "content": f"Conversation summary so far: {summary}"}] + kept
        return kept

    async def persist_message(
        self,
        conversation: Conversation,
        *,
        role: str,
        content: str,
        intent: str | None = None,
        agent_key: str | None = None,
        model_config_id: uuid.UUID | None = None,
        tokens_in: int | None = None,
        tokens_out: int | None = None,
        latency_ms: int | None = None,
        guardrail_flags: list[str] | None = None,
    ) -> ConversationMessage:
        """Append a message and update conversation state."""
        message = ConversationMessage(
            conversation_id=conversation.id,
            role=role,
            content=content,
            intent=intent,
            agent_key=agent_key,
            model_config_id=model_config_id,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            latency_ms=latency_ms,
            guardrail_flags=guardrail_flags or [],
        )
        self.db.add(message)
        await self.db.flush()
        conversation.last_intent = intent or conversation.last_intent
        conversation.last_agent_key = agent_key or conversation.last_agent_key
        conversation.last_model_config_id = model_config_id or conversation.last_model_config_id
        await self.db.flush()
        return message

    async def _load_messages(self, conversation_id: uuid.UUID) -> list[ConversationMessage]:
        """All messages oldest-first (retention pruning lands in Phase 9)."""
        result = await self.db.execute(
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id == conversation_id)
            .order_by(ConversationMessage.created_at.asc())
        )
        return list(result.scalars().all())

    async def _summarize_older(
        self, conversation: Conversation, older: list[dict[str, str]]
    ) -> str:
        """Deterministic extractive summary (LLM summarizer lands in Phase 9).

        Takes the first customer message and the final two messages to anchor
        the summary; persisted in ``conversation_summaries``.
        """
        parts = [
            older[0]["content"][:200] if older else "",
            older[-2]["content"][:200] if len(older) > 1 else "",
            older[-1]["content"][:200] if older else "",
        ]
        summary = " … ".join(p for p in parts if p) or "(no earlier context)"
        await self._upsert_summary(conversation, summary, len(older))
        return summary

    async def _upsert_summary(self, conversation: Conversation, summary: str, covered: int) -> None:
        """Persist the rolling summary row."""
        existing = (
            await self.db.execute(
                select(ConversationSummary).where(
                    ConversationSummary.conversation_id == conversation.id
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            self.db.add(
                ConversationSummary(
                    conversation_id=conversation.id,
                    summary=summary,
                    covered_message_count=covered,
                )
            )
        else:
            existing.summary = summary
            existing.covered_message_count = covered
        await self.db.flush()
        logger.debug("context.summary_updated", conversation_id=str(conversation.id))

    @staticmethod
    def _budget(context_window: int | None) -> int:
        """Effective token budget for assembled history (response headroom reserved)."""
        window = context_window or DEFAULT_CONTEXT_TOKEN_BUDGET
        return max(1024, window - RESERVED_FOR_RESPONSE)
