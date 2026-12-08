"""Graph + chat flow tests with a mocked LLM (deterministic, no API keys)."""

from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import patch

import pytest

from app.ai.agents import OrderAgent, ProductAgent
from app.ai.agents.base_agent import AgentDeps
from app.ai.context.context_manager import ContextManager
from app.ai.orchestration.graph import run_graph
from app.ai.orchestration.state import empty_state
from app.ai.tools.base_tool import Tool, ToolRegistry, ToolResult
from app.ai.tools.magento import (
    MagentoCategorySearchInput,
    MagentoOrderGetInput,
    MagentoOrderListInput,
    MagentoProductSearchInput,
)
from app.ai.tools.registry import build_default_registry
from app.services.chat_service import ChatService


class FakeLLM:
    """LLM stub that answers deterministically."""

    async def available(self, tenant_id: object, purpose: str) -> bool:
        return True

    async def complete(
        self,
        messages: list[dict[str, str]],
        tenant_id: object,
        purpose: str = "conversation",
        **kwargs: object,
    ) -> Any:
        class R:
            content = f"mocked response for purpose={purpose}"
            tokens_in = 10
            tokens_out = 5

        return R()


@pytest.fixture()
def deps(session_factory: Any) -> Any:
    """AgentDeps bound to a fresh session."""
    from collections.abc import AsyncIterator

    class Deps(AgentDeps):
        pass

    factory = session_factory

    async def make() -> AsyncIterator[AgentDeps]:
        async with factory() as session, session.begin():
            llm = FakeLLM()
            tenant = uuid.uuid4()
            yield AgentDeps(
                db=session,
                llm=llm,
                tools=build_default_registry(),
                context=ContextManager(session),
                tenant_id=tenant,
                conversation_id=uuid.uuid4(),
            )

    return make


async def test_graph_routes_to_order_agent(session_factory: Any) -> None:
    async with session_factory() as session, session.begin():
        deps = AgentDeps(
            db=session,
            llm=FakeLLM(),
            tools=build_default_registry(),
            context=ContextManager(session),
            tenant_id=uuid.uuid4(),
            conversation_id=uuid.uuid4(),
        )
        state = empty_state(
            tenant_id=deps.tenant_id,
            conversation_id=deps.conversation_id,
            session_id="sess-1",
            message="Where is my order?",
            history=[],
        )
        result = await run_graph(state, deps)
        assert result["intent"] == "order"
        assert result["agent_key"] == "order_agent"
        # Guest without a logged-in account → privacy notice + login advice,
        # never order data.
        assert "privacy and security reasons" in result["response"]
        assert "log into your account" in result["response"]
        assert result.get("suggestions")
        assert result.get("tool_results") == []


async def test_support_agent_creates_real_ticket(session_factory: Any) -> None:
    """Guests first provide contact details (structured form), then get a ticket."""
    async with session_factory() as session, session.begin():
        deps = AgentDeps(
            db=session,
            llm=FakeLLM(),
            tools=build_default_registry(),
            context=ContextManager(session),
            tenant_id=uuid.uuid4(),
            conversation_id=uuid.uuid4(),
        )
        state = empty_state(
            tenant_id=deps.tenant_id,
            conversation_id=deps.conversation_id,
            session_id="sess-2",
            message="This is broken, I need a support ticket",
            history=[],
        )
        result = await run_graph(state, deps)
        assert result["agent_key"] in ("support_agent", "escalation_agent")
        # Guest without contact email → structured collect-details ask.
        assert [f["key"] for f in result.get("required_details", [])] == ["name", "email"]

        # Details submitted → ticket created with the contact on file.
        contact = {"name": "Mujtaba", "email": "guest@example.io"}
        deps.contact_details = contact
        state = empty_state(
            tenant_id=deps.tenant_id,
            conversation_id=deps.conversation_id,
            session_id="sess-2",
            message="I've now provided the contact details you asked for — "
            "please use them to continue my request.",
            history=[],
            contact_details=contact,
            intent_override="support",
        )
        result = await run_graph(state, deps)
        assert result["intent_method"] == "override"
        tool_results = result.get("tool_results", [])
        assert any(t.get("ok") for t in tool_results)
        ticket_id = next(
            (
                t["data"]["ticket_id"]
                for t in tool_results
                if t.get("ok") and t["data"].get("ticket_id")
            ),
            None,
        )
        assert ticket_id is not None


async def test_chat_service_persists_conversation(session_factory: Any, app: Any) -> None:
    """End-to-end: chat turn persists conversation + messages."""

    async with session_factory() as session, session.begin():
        tenant_id = uuid.uuid4()
        service = ChatService(session)
        result = await service.run_turn(
            tenant_id=tenant_id,
            session_id="test-session-1",
            message="I want to return a product",
        )
        assert result["intent"] == "order"
        assert result["conversation_id"]

        conversation_id = uuid.UUID(result["conversation_id"])
        # second turn continues the same conversation
        result2 = await service.run_turn(
            tenant_id=tenant_id,
            session_id="test-session-1",
            message="actually just tell me your return policy",
        )
        assert result2["conversation_id"] == result["conversation_id"]

        # messages persisted
        from sqlalchemy import select

        from database.models import ConversationMessage

        messages = (
            (
                await session.execute(
                    select(ConversationMessage).where(
                        ConversationMessage.conversation_id == conversation_id
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(messages) == 4  # 2 customer + 2 assistant


async def test_chat_rejects_oversized_message(session_factory: Any) -> None:
    from app.core.exceptions import ValidationFailedError

    async with session_factory() as session, session.begin():
        service = ChatService(session)
        with pytest.raises(ValidationFailedError):
            await service.run_turn(
                tenant_id=uuid.uuid4(),
                session_id="sess-oversize",
                message="x" * 4001,
            )


async def test_cancellation_confirmation_gate(session_factory: Any) -> None:
    """Cancel flow: first turn stores a pending action; 'confirm' executes it."""
    from app.services.chat_service import ChatService

    async with session_factory() as session, session.begin():
        service = ChatService(session)
        tenant_id = uuid.uuid4()

        first = await service.run_turn(
            tenant_id=tenant_id,
            session_id="cancel-gate-1",
            message="I want to cancel order #123456",
        )
        assert "To confirm" in first["response"]

        second = await service.run_turn(
            tenant_id=tenant_id,
            session_id="cancel-gate-1",
            message="confirm",
        )
        # The unconfigured Magento tool degrades structurally — never fake success.
        assert second["degraded_reason"] == "configuration_error"
        assert not second["tool_results"][0]["ok"]
        assert "isn't configured" in second["response"] or "couldn't complete" in second["response"]


class _FakeCategorySearchTool(Tool):
    """Category search stub returning an Electronics match; records params."""

    name = "magento_category_search"
    description = "Fake category search"
    input_model = MagentoCategorySearchInput

    def __init__(self, calls: list[tuple[str, dict[str, Any]]]) -> None:
        self._calls = calls

    async def execute(self, ctx: Any, params: Any) -> ToolResult:
        self._calls.append(("magento_category_search", params.model_dump()))
        match = {
            "id": 2,
            "name": "Electronics",
            "category_ids": [2],
        }
        return ToolResult(ok=True, data={"categories": [match], "count": 1})


class _FakeProductSearchTool(Tool):
    """Product search stub that only matches category-filtered queries."""

    name = "magento_product_search"
    description = "Fake product search"
    input_model = MagentoProductSearchInput

    def __init__(self, calls: list[tuple[str, dict[str, Any]]]) -> None:
        self._calls = calls

    async def execute(self, ctx: Any, params: Any) -> ToolResult:
        self._calls.append(("magento_product_search", params.model_dump()))
        if params.category_ids:
            return ToolResult(
                ok=True,
                data={
                    "products": [
                        {
                            "name": "Bluetooth Headphones",
                            "sku": "ELC-HP-001",
                            "price": 99.0,
                            "in_stock": True,
                        }
                    ],
                    "count": 1,
                },
            )
        return ToolResult(ok=True, data={"products": [], "count": 0})


async def test_product_agent_category_flow(session_factory: Any) -> None:
    """'Find and list all products under category Electronics' filters by the
    resolved category ids — the extracted query must keep 'electronics'."""
    calls: list[tuple[str, dict[str, Any]]] = []
    registry = ToolRegistry()
    registry.register(_FakeCategorySearchTool(calls))
    registry.register(_FakeProductSearchTool(calls))

    async with session_factory() as session, session.begin():
        deps = AgentDeps(
            db=session,
            llm=FakeLLM(),
            tools=registry,
            context=ContextManager(session),
            tenant_id=uuid.uuid4(),
            conversation_id=uuid.uuid4(),
        )
        state = empty_state(
            tenant_id=deps.tenant_id,
            conversation_id=deps.conversation_id,
            session_id="sess-category",
            message="Find and list all products under category Electronics",
            history=[],
        )
        with patch("app.ai.agents.BaseAgent.respond") as respond:
            respond.return_value = ("Here are the Electronics products.", False)
            result = await ProductAgent().run(deps, state)

    assert result["response"] == "Here are the Electronics products."
    category_calls = [p for name, p in calls if name == "magento_category_search"]
    product_calls = [p for name, p in calls if name == "magento_product_search"]
    assert category_calls and category_calls[0]["query"] == "electronics"
    assert product_calls and product_calls[0]["category_ids"] == [2]
    assert product_calls[0]["query"] == ""


class _RecordingOrderGetTool(Tool):
    """Order GET stub: records params, returns an order owned by customer 7."""

    name = "magento_order_get"
    description = "Fake order details"
    input_model = MagentoOrderGetInput

    def __init__(self, calls: list[tuple[str, dict[str, Any], str | None]]) -> None:
        self._calls = calls

    async def execute(self, ctx: Any, params: Any) -> ToolResult:
        self._calls.append(("magento_order_get", params.model_dump(), ctx.customer_id))
        order = {
            "id": params.order_id,
            "status": "processing",
            "total": "288.0 USD",
            "customer_id": "7",
            "customer_email": "guest@example.io",
            "can_cancel": False,
            "items": [
                {
                    "sku": "ELC-HP-003",
                    "name": "Vela Sport Wireless Earbuds",
                    "qty": 1.0,
                    "price": 99.0,
                }
            ],
        }
        return ToolResult(ok=True, data={"order": order})


class _FakeOrderListTool(Tool):
    """Order list stub; records params + tool-context customer, returns canned orders."""

    name = "magento_order_list"
    description = "Fake order list"
    input_model = MagentoOrderListInput

    def __init__(self, calls: list[tuple[str, dict[str, Any], str | None]]) -> None:
        self._calls = calls

    async def execute(self, ctx: Any, params: Any) -> ToolResult:
        self._calls.append(("magento_order_list", params.model_dump(), ctx.customer_id))
        if params.customer_email or params.customer_id or ctx.customer_id:
            order = {"id": "000000010", "status": "processing", "total": "59.99"}
            return ToolResult(ok=True, data={"orders": [order], "count": 1})
        return ToolResult(ok=True, data={"orders": [], "count": 0})


async def test_order_agent_privacy_gate_for_guests(session_factory: Any) -> None:
    """Guest without a logged-in account → privacy notice, no order lookup."""
    calls: list[tuple[str, dict[str, Any], str | None]] = []
    registry = ToolRegistry()
    registry.register(_FakeOrderListTool(calls))

    async with session_factory() as session, session.begin():
        deps = AgentDeps(
            db=session,
            llm=FakeLLM(),
            tools=registry,
            context=ContextManager(session),
            tenant_id=uuid.uuid4(),
            conversation_id=uuid.uuid4(),
        )
        state = empty_state(
            tenant_id=deps.tenant_id,
            conversation_id=deps.conversation_id,
            session_id="sess-guest-privacy",
            message="Where is my order?",
            history=[],
        )
        result = await OrderAgent().run(deps, state)

    assert calls == []  # never fetches orders for guests
    assert "privacy and security reasons" in result["response"]
    assert "log into your account" in result["response"]
    assert "Create support ticket" in result["suggestions"]


async def test_order_agent_logged_in_sees_own_orders(session_factory: Any) -> None:
    """Logged-in customer → orders listed for their own account id."""
    calls: list[tuple[str, dict[str, Any], str | None]] = []
    registry = ToolRegistry()
    registry.register(_FakeOrderListTool(calls))

    async with session_factory() as session, session.begin():
        deps = AgentDeps(
            db=session,
            llm=FakeLLM(),
            tools=registry,
            context=ContextManager(session),
            tenant_id=uuid.uuid4(),
            conversation_id=uuid.uuid4(),
            customer_id="42",
        )
        state = empty_state(
            tenant_id=deps.tenant_id,
            conversation_id=deps.conversation_id,
            session_id="sess-logged-in",
            message="Where is my order?",
            history=[],
        )
        with patch("app.ai.agents.BaseAgent.respond") as respond:
            respond.return_value = ("Here are your orders.", False)
            result = await OrderAgent().run(deps, state)

    assert calls and calls[0][1]["limit"] == 5 and calls[0][1]["customer_email"] is None
    assert calls[0][2] == "42"  # tool context carries the logged-in customer
    assert result["response"] == "Here are your orders."
    assert result["suggestions"]


async def test_guest_asking_for_specific_order_gets_login_ask(session_factory: Any) -> None:
    """Guest with an order number → login ask for that order, no tool call."""
    calls: list[tuple[str, dict[str, Any], str | None]] = []
    registry = ToolRegistry()
    registry.register(_FakeOrderListTool(calls))

    async with session_factory() as session, session.begin():
        deps = AgentDeps(
            db=session,
            llm=FakeLLM(),
            tools=registry,
            context=ContextManager(session),
            tenant_id=uuid.uuid4(),
            conversation_id=uuid.uuid4(),
        )
        state = empty_state(
            tenant_id=deps.tenant_id,
            conversation_id=deps.conversation_id,
            session_id="sess-guest-order-ref",
            message="Order # 000000002 provide details",
            history=[],
        )
        result = await OrderAgent().run(deps, state)

    assert calls == []  # never fetches order data for guests
    assert "log into the account you used for order #000000002" in result["response"]


async def test_logged_in_cannot_view_another_customers_order(session_factory: Any) -> None:
    """Ownership gate: order belonging to another account is never disclosed."""
    calls: list[tuple[str, dict[str, Any], str | None]] = []
    registry = ToolRegistry()
    registry.register(_RecordingOrderGetTool(calls))

    async with session_factory() as session, session.begin():
        deps = AgentDeps(
            db=session,
            llm=FakeLLM(),
            tools=registry,
            context=ContextManager(session),
            tenant_id=uuid.uuid4(),
            conversation_id=uuid.uuid4(),
            customer_id="42",
        )
        state = empty_state(
            tenant_id=deps.tenant_id,
            conversation_id=deps.conversation_id,
            session_id="sess-cross-customer",
            message="Order # 000000002 provide details",
            history=[],
        )
        result = await OrderAgent().run(deps, state)

    assert calls and calls[0][0] == "magento_order_get"
    assert calls[0][1]["order_id"] == "000000002"
    assert "doesn't belong to your account" in result["response"]
    assert result["response"].find("000000002") == -1 or "log into that one" in result["response"]


async def test_logged_in_can_view_own_order_details(session_factory: Any) -> None:
    """Ownership verified → full order details are shown."""
    calls: list[tuple[str, dict[str, Any], str | None]] = []
    registry = ToolRegistry()
    registry.register(_RecordingOrderGetTool(calls))

    async with session_factory() as session, session.begin():
        deps = AgentDeps(
            db=session,
            llm=FakeLLM(),
            tools=registry,
            context=ContextManager(session),
            tenant_id=uuid.uuid4(),
            conversation_id=uuid.uuid4(),
            customer_id="7",
        )
        state = empty_state(
            tenant_id=deps.tenant_id,
            conversation_id=deps.conversation_id,
            session_id="sess-own-order",
            message="Order # 000000002 provide details",
            history=[],
        )
        with patch("app.ai.agents.BaseAgent.respond") as respond:
            respond.return_value = ("Here are the details of your order.", False)
            result = await OrderAgent().run(deps, state)

    assert result["response"] == "Here are the details of your order."
    assert result["tool_results"][0]["ok"]


async def test_order_owned_by_checkout_email_is_disclosed(session_factory: Any) -> None:
    """Guest-checkout order placed with the logged-in customer's email counts
    as theirs (account id matches OR checkout email matches)."""
    calls: list[tuple[str, dict[str, Any], str | None]] = []
    registry = ToolRegistry()
    registry.register(_RecordingOrderGetTool(calls))

    async with session_factory() as session, session.begin():
        deps = AgentDeps(
            db=session,
            llm=FakeLLM(),
            tools=registry,
            context=ContextManager(session),
            tenant_id=uuid.uuid4(),
            conversation_id=uuid.uuid4(),
            customer_id="42",  # different account id…
            customer_email="GUEST@example.io",  # …but same checkout email (case-insensitive)
        )
        state = empty_state(
            tenant_id=deps.tenant_id,
            conversation_id=deps.conversation_id,
            session_id="sess-email-owned",
            message="Order # 000000002 provide details",
            history=[],
        )
        with patch("app.ai.agents.BaseAgent.respond") as respond:
            respond.return_value = ("Here are the details of your order.", False)
            result = await OrderAgent().run(deps, state)

    assert result["response"] == "Here are the details of your order."
    assert result["tool_results"][0]["ok"]


async def test_order_with_mismatched_identity_is_refused(session_factory: Any) -> None:
    """Neither account id nor checkout email matches → refused, no details."""
    calls: list[tuple[str, dict[str, Any], str | None]] = []
    registry = ToolRegistry()
    registry.register(_RecordingOrderGetTool(calls))

    async with session_factory() as session, session.begin():
        deps = AgentDeps(
            db=session,
            llm=FakeLLM(),
            tools=registry,
            context=ContextManager(session),
            tenant_id=uuid.uuid4(),
            conversation_id=uuid.uuid4(),
            customer_id="42",
            customer_email="someone.else@example.io",
        )
        state = empty_state(
            tenant_id=deps.tenant_id,
            conversation_id=deps.conversation_id,
            session_id="sess-email-mismatch",
            message="Order # 000000002 provide details",
            history=[],
        )
        result = await OrderAgent().run(deps, state)

    assert "doesn't belong to your account" in result["response"]
    assert "Vela Sport" not in result["response"]  # order contents never leak
