"""Chat orchestration service — one turn end to end.

Persists conversations/messages/usage, handles confirmation gates for
dangerous tools, and degrades explicitly when the LLM or an integration is
unconfigured (never fakes fluency).
"""

from __future__ import annotations

import time
import uuid
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.agents.base_agent import AgentDeps
from app.ai.context.context_manager import ContextManager
from app.ai.context.details import extract_details, merge_details
from app.ai.guardrails.policy_enforcement import GuardrailPolicyService
from app.ai.orchestration.graph import run_graph
from app.ai.orchestration.llm_client import LLMClient
from app.ai.orchestration.state import AgentState, empty_state
from app.ai.suggestions import SuggestionService
from app.ai.tools.custom_tool import GenericHttpTool
from app.ai.tools.registry import build_registry_for_tenant
from app.core.exceptions import (
    AuthorizationError,
    GuardrailBlockedError,
    ValidationFailedError,
)
from app.services.tool_settings_service import ToolSettingsService
from database.models import Conversation
from database.repositories import StoreRepository

logger = structlog.get_logger(__name__)

CONFIRMATION_KEYWORDS = ("confirm", "yes", "do it", "go ahead", "please proceed")

# "What details do you need?"-type follow-ups: instead of prose, the pending
# structured form is re-emitted (only while a detail-collection ask is open).
DETAIL_INQUIRY_PATTERNS = (
    "what details",
    "which details",
    "what info",
    "what information",
    "what do you need",
    "what do i need to provide",
    "what should i provide",
    "what do you want me to provide",
    "what are the details",
    "need from me",
    "you need from me",
)


class ChatService:
    """Runs a chat turn for an authenticated principal (dashboard test + Phase 8 widget)."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.context = ContextManager(db)
        self.guardrails = GuardrailPolicyService(db)

    async def run_turn(
        self,
        *,
        tenant_id: uuid.UUID,
        session_id: str,
        message: str,
        customer_id: str | None = None,
        customer_email: str | None = None,
        store_id: uuid.UUID | None = None,
        details: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Execute one turn and return the structured result."""
        if not message or not message.strip():
            raise ValidationFailedError("Message must not be empty.")
        if len(message) > 4000:
            raise ValidationFailedError("Message exceeds the 4000 character limit.")

        input_verdict = await self.guardrails.check_input(tenant_id, message)
        if input_verdict.blocked:
            from app.core.metrics import GUARDRAIL_BLOCKS

            GUARDRAIL_BLOCKS.inc(("input",))
            logger.info(
                "chat.blocked_by_guardrail",
                tenant_id=str(tenant_id),
                flags=input_verdict.flags,
            )
            raise GuardrailBlockedError(
                "The message was blocked by a content policy.",
                details={"flags": input_verdict.flags},
            )
        if input_verdict.sanitized and input_verdict.sanitized != message:
            message = input_verdict.sanitized

        conversation = await self._get_or_create_conversation(
            tenant_id, session_id, store_id, customer_id
        )

        # Collect contact details the customer volunteered (raw message, pre-
        # masking) or submitted through the structured details form. Details
        # feed guest identity (e.g. email-based order lookup) but stay out of
        # LLM context — the guardrail-masked text is what the model sees.
        settings = dict(conversation.settings or {})
        contact_on_file = (
            settings.get("contact_details")
            if isinstance(settings.get("contact_details"), dict)
            else {}
        )
        collected = merge_details(contact_on_file, details, extract_details(message))
        intent_override: str | None = None
        detail_submission = False
        collected_new = bool(collected) and collected != contact_on_file
        pending_collect = (
            settings.get("collect_details")
            if isinstance(settings.get("collect_details"), dict)
            else None
        )
        if collected_new:
            settings["contact_details"] = collected
        if pending_collect and (
            collected_new or (intent_override is None and self._is_detail_inquiry(message))
        ):
            required = [f for f in pending_collect.get("required", []) if f]
            if collected_new and all(collected.get(f) for f in required):
                # All required details in → resume the original intent.
                settings["collect_details"] = None
                detail_submission = True
            # Otherwise re-ask (structured form) for the missing fields,
            # whether the customer submitted some details or just asked
            # what details are needed.
            intent_override = pending_collect.get("purpose")
        if collected_new:
            conversation.settings = settings

        # Confirmation gate for pending dangerous actions.
        pending = self._load_pending_confirmation(conversation)
        if pending and self._is_confirmation(message):
            return await self._execute_pending(conversation, pending)

        history = await self.context.build_context(conversation)
        # Detail-submission turns resume the original intent with a clear
        # synthetic message (details themselves stay out of LLM context).
        agent_message = (
            "I've now provided the contact details you asked for — "
            "please use them to continue my request."
            if detail_submission
            else message.strip()
        )
        state = empty_state(
            tenant_id=tenant_id,
            conversation_id=conversation.id,
            session_id=session_id,
            message=agent_message,
            history=history,
            customer_id=customer_id,
            contact_details=collected,
            intent_override=intent_override,
        )

        started = time.perf_counter()
        llm = LLMClient(self.db)
        disabled = await ToolSettingsService(self.db).disabled_tools(tenant_id)
        custom_tools = await self._custom_tools(tenant_id)
        deps = AgentDeps(
            db=self.db,
            llm=llm,
            tools=build_registry_for_tenant(disabled, custom_tools),
            context=self.context,
            tenant_id=tenant_id,
            conversation_id=conversation.id,
            customer_id=customer_id,
            customer_email=customer_email,
            contact_details=collected,
            extra_allowed_tools={t.name for t in custom_tools},
        )
        result = await run_graph(state, deps)
        latency_ms = int((time.perf_counter() - started) * 1000)

        # Output guardrails: PII/secret leakage and (when KB context exists) grounding.
        response_text = result.get("response", "")
        output_verdict = await self.guardrails.check_output(tenant_id, response_text)
        flags = list(input_verdict.flags) + list(output_verdict.flags)
        if output_verdict.blocked:
            response_text = (
                "I can't share that response because it violates a content "
                "policy. Please rephrase your question."
            )
            flags.append("output_blocked")
            result["response"] = response_text
            result["degraded_reason"] = "output_guardrail_blocked"
        result["guardrail_flags"] = flags

        from app.core.metrics import CHAT_TURNS, GUARDRAIL_BLOCKS, TOKENS

        if output_verdict.blocked:
            GUARDRAIL_BLOCKS.inc(("output",))
        CHAT_TURNS.inc((result.get("intent") or "unknown", result.get("agent_key") or "unknown"))
        TOKENS.inc(("in",), result.get("tokens_in", 0))
        TOKENS.inc(("out",), result.get("tokens_out", 0))

        # Dynamic quick-reply suggestions (validated, privacy-safe, LLM only
        # for ambiguous turns). Failures fall back to the predefined catalog.
        result["suggestions"] = await self._suggestions_for_turn(
            tenant_id=tenant_id,
            conversation=conversation,
            customer_id=customer_id,
            customer_email=customer_email,
            state=state,
            result=result,
        )

        await self._persist_turn(conversation, state, result, latency_ms)
        return self._result_payload(conversation, result, latency_ms)

    # ------------------------------------------------------------- suggestions

    async def _suggestions_for_turn(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation: Conversation,
        customer_id: str | None,
        customer_email: str | None,
        state: AgentState,
        result: AgentState,
    ) -> list[dict[str, str | None]]:
        """Dynamic quick-reply suggestions for this turn."""
        from sqlalchemy import func, select

        from database.models import Store as StoreModel
        from database.models import StoreIntegration

        try:
            magento_enabled = bool(
                (
                    await self.db.execute(
                        select(func.count())
                        .select_from(StoreIntegration)
                        .join(StoreModel, StoreIntegration.store_id == StoreModel.id)
                        .where(
                            StoreModel.tenant_id == tenant_id,
                            StoreModel.deleted_at.is_(None),
                            StoreIntegration.is_connected.is_(True),
                        )
                    )
                ).scalar_one()
            )
        except Exception:  # noqa: BLE001 — suggestions must never break a turn
            magento_enabled = False
        logged_in = bool(customer_id or customer_email or conversation.customer_id)
        stage = self._conversation_stage(result)
        service = SuggestionService(LLMClient(self.db))
        raw_suggestions: list[Any] = list(result.get("suggestions") or [])
        return await service.for_turn(
            tenant_id=tenant_id,
            intent=result.get("intent"),
            stage=stage,
            message=state.get("message", ""),
            response=result.get("response", ""),
            logged_in=logged_in,
            magento_enabled=magento_enabled,
            agent_suggestions=[str(s) for s in raw_suggestions if isinstance(s, str)],
        )

    @staticmethod
    def _conversation_stage(result: AgentState) -> str:
        """Conversation stage for suggestion selection."""
        tool_results = result.get("tool_results", [])
        if any(t.get("ok") and t.get("data") for t in tool_results):
            return "resolved"
        if any(t.get("ok") for t in tool_results):
            return "no_results"
        return "ask"

    # ------------------------------------------------------------ persistence

    async def _custom_tools(self, tenant_id: uuid.UUID) -> list[Any]:
        """Tenant-defined custom tools as live tool instances."""
        from sqlalchemy import select

        from database.models import CustomTool as CustomToolModel

        rows = (
            (
                await self.db.execute(
                    select(CustomToolModel).where(
                        CustomToolModel.tenant_id == tenant_id,
                        CustomToolModel.enabled.is_(True),
                        CustomToolModel.deleted_at.is_(None),
                    )
                )
            )
            .scalars()
            .all()
        )
        return [GenericHttpTool(row) for row in rows]

    async def _get_or_create_conversation(
        self,
        tenant_id: uuid.UUID,
        session_id: str,
        store_id: uuid.UUID | None,
        customer_id: str | None,
    ) -> Conversation:
        """Find the open conversation for the session or create it."""
        conversation = (
            await self.db.execute(
                select(Conversation).where(
                    Conversation.tenant_id == tenant_id,
                    Conversation.session_id == session_id,
                    Conversation.status == "open",
                )
            )
        ).scalar_one_or_none()
        if conversation is None:
            if store_id is not None:
                store = await StoreRepository(self.db).get(store_id)
                if store is None or store.tenant_id != tenant_id:
                    raise AuthorizationError("Store does not belong to your tenant.")
            conversation = Conversation(
                tenant_id=tenant_id,
                store_id=store_id,
                session_id=session_id,
                customer_id=customer_id,
            )
            self.db.add(conversation)
            await self.db.flush()
        return conversation

    async def _persist_turn(
        self,
        conversation: Conversation,
        state: AgentState,
        result: AgentState,
        latency_ms: int,
    ) -> None:
        """Persist customer + assistant messages and roll up usage."""
        await self.context.persist_message(
            conversation, role="customer", content=state.get("message", "")
        )
        model_config_id = (
            uuid.UUID(result["model_config_id"]) if result.get("model_config_id") else None
        )
        assistant_message = await self.context.persist_message(
            conversation,
            role="assistant",
            content=result.get("response", ""),
            intent=result.get("intent"),
            agent_key=result.get("agent_key"),
            model_config_id=model_config_id,
            tokens_in=result.get("tokens_in", 0),
            tokens_out=result.get("tokens_out", 0),
            latency_ms=latency_ms,
            guardrail_flags=result.get("guardrail_flags", []),
        )
        result["assistant_message_id"] = str(assistant_message.id)
        usage = dict(conversation.token_usage or {})
        usage["tokens_in"] = usage.get("tokens_in", 0) + result.get("tokens_in", 0)
        usage["tokens_out"] = usage.get("tokens_out", 0) + result.get("tokens_out", 0)
        conversation.token_usage = usage
        conversation.escalated = conversation.escalated or bool(result.get("escalated"))
        if result.get("escalated"):
            conversation.status = "escalated"
        pending = result.get("pending_confirmation")
        if pending:
            self._store_pending_confirmation(conversation, pending)
        required = result.get("required_details") or []
        if required:
            # Remember the detail-collection request so the next turn's
            # submitted values resume the original intent.
            conversation.settings = {
                **(conversation.settings or {}),
                "collect_details": {
                    "purpose": result.get("intent") or "order",
                    "fields": [f.get("key") for f in required if f.get("key")],
                    "required": [f.get("key") for f in required if f.get("required")],
                },
            }
        await self.db.flush()

    # ------------------------------------------------------ confirmation gates
    def _load_pending_confirmation(self, conversation: Conversation) -> dict[str, Any] | None:
        """Pending dangerous action awaiting customer confirmation."""
        settings = conversation.settings if hasattr(conversation, "settings") else None
        pending = (settings or {}).get("pending_confirmation")
        return pending if isinstance(pending, dict) else None

    def _store_pending_confirmation(
        self, conversation: Conversation, pending: dict[str, Any]
    ) -> None:
        """Record a pending confirmation on the conversation."""
        conversation.settings = {**(conversation.settings or {}), "pending_confirmation": pending}

    @staticmethod
    def _is_confirmation(message: str) -> bool:
        """True when the message confirms the pending action."""
        lowered = message.lower().strip()
        return any(kw in lowered for kw in CONFIRMATION_KEYWORDS)

    @staticmethod
    def _is_detail_inquiry(message: str) -> bool:
        """True when the customer asks what details are needed.

        Such follow-ups re-emit the pending structured form instead of
        answering with a prose list of requirements.
        """
        lowered = message.lower().strip().rstrip(".!?")
        return any(pattern in lowered for pattern in DETAIL_INQUIRY_PATTERNS)

    async def _execute_pending(
        self, conversation: Conversation, pending: dict[str, Any]
    ) -> dict[str, Any]:
        """Run the confirmed dangerous action through the security layer."""
        tool_name = pending.get("tool", "")
        params = pending.get("params", {})
        tenant_id = uuid.UUID(str(conversation.tenant_id))
        llm = LLMClient(self.db)
        disabled = await ToolSettingsService(self.db).disabled_tools(tenant_id)
        custom_tools = await self._custom_tools(tenant_id)
        deps = AgentDeps(
            db=self.db,
            llm=llm,
            tools=build_registry_for_tenant(disabled, custom_tools),
            context=self.context,
            tenant_id=tenant_id,
            conversation_id=conversation.id,
            customer_id=conversation.customer_id,
            confirmed_actions={tool_name},
            extra_allowed_tools={t.name for t in custom_tools},
        )
        result = await deps.tools.execute(tool_name, deps.tool_context(None), params)
        # Clear the pending action either way.
        conversation.settings = {
            **(conversation.settings or {}),
            "pending_confirmation": None,
        }
        started = 0
        await self.context.persist_message(
            conversation, role="customer", content="(confirmed the pending action)"
        )
        if result.ok:
            response = f"Done — your request has been processed. Details: {result.data}"
        else:
            response = (
                "I couldn't complete the confirmed action right now. "
                f"Reason: {result.error_message}. I can create a support ticket "
                "if you'd like a human to take over."
            )
        await self.context.persist_message(
            conversation, role="assistant", content=response, agent_key="order_agent"
        )
        await self.db.flush()
        logger.info("chat.pending_executed", tool=tool_name, ok=result.ok)
        return {
            "conversation_id": str(conversation.id),
            "response": response,
            "intent": "order",
            "agent_key": "order_agent",
            "tool_results": [result.to_state()],
            "escalated": False,
            "degraded_reason": None if result.ok else result.error_code,
            "tokens_in": 0,
            "tokens_out": 0,
            "latency_ms": started,
        }

    # ---------------------------------------------------------------- payload
    @staticmethod
    def _result_payload(
        conversation: Conversation, result: AgentState, latency_ms: int
    ) -> dict[str, Any]:
        """Structured API response for one turn."""
        return {
            "conversation_id": str(conversation.id),
            "response": result.get("response", ""),
            "intent": result.get("intent"),
            "intent_confidence": result.get("intent_confidence"),
            "intent_method": result.get("intent_method"),
            "agent_key": result.get("agent_key"),
            "tool_results": result.get("tool_results", []),
            "citations": result.get("citations", []),
            "required_details": result.get("required_details", []),
            "suggestions": result.get("suggestions", []),
            "escalated": bool(result.get("escalated")),
            "assistant_message_id": result.get("assistant_message_id"),
            "degraded_reason": result.get("degraded_reason"),
            "tokens_in": result.get("tokens_in", 0),
            "tokens_out": result.get("tokens_out", 0),
            "latency_ms": latency_ms,
        }
