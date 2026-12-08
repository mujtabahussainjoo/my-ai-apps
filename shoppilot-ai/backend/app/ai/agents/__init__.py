"""Specialist agents for the ShopPilot AI engine.

Each agent has a real responsibility: tool use through the security layer,
graceful degradation when an integration is unconfigured, escalation paths —
never a bare LLM wrapper.
"""

from __future__ import annotations

import json
import re
from typing import Any

import structlog

from app.ai.agents.base_agent import AgentDeps, BaseAgent
from app.ai.context.details import detail_form_spec
from app.ai.tools.base_tool import ToolResult

logger = structlog.get_logger(__name__)

NOT_CONFIGURED_NOTE = "This part of the assistant needs the store integration to be configured."


def _format_tool_error(result: ToolResult) -> str:
    """Human-facing text for a failed tool run."""
    if result.error_code == "confirmation_required":
        return "CONFIRMATION_REQUIRED"
    if result.error_code == "configuration_error":
        return (
            "I can't access the store data right now because the store "
            "integration isn't configured yet. An administrator can connect it "
            "in the admin dashboard."
        )
    return (
        "I couldn't complete that request just now. I've logged the issue and "
        "can create a support ticket if you'd like help from a human."
    )


class OrderAgent(BaseAgent):
    """Order status, history, cancellations, returns, refunds."""

    key = "order_agent"
    allowed_tools = {"magento_order_get", "magento_order_list", "magento_order_cancel"}
    default_response = (
        "I can help with order questions. To look up your order I need the "
        "store integration to be configured — an administrator can connect it "
        "in the admin dashboard. Would you like me to create a support ticket "
        "in the meantime?"
    )

    # Guests are never shown order data — even with a volunteered email —
    # unless they are logged into the account that owns the orders.
    GUEST_ORDER_MESSAGE = (
        "However, for privacy and security reasons, I can't access or retrieve "
        "personal order information directly. I recommend checking your email "
        "for any order confirmation or shipping updates. You can also visit "
        "the website where you placed the order and log into your account to "
        "view the order status. If you're still having trouble, I can create "
        "a support ticket for you. Would you like me to do that?"
    )
    GUEST_ORDER_SUGGESTIONS = [
        "Create support ticket",
        "Returns policy",
        "Shipping information",
    ]

    async def run(self, deps: AgentDeps, state: dict[str, Any]) -> dict[str, Any]:
        """Resolve order data via tools, then compose the response."""
        intent = state.get("intent", "order")
        message = state.get("message", "")
        lowered = message.lower()

        if "cancel" in lowered:
            return await self._cancel_flow(deps, state)

        if intent == "order":
            # Order data is only shown to a logged-in customer about their own
            # account; guests get the privacy notice + login advice instead.
            logged_in_customer = deps.customer_id or state.get("customer_id")
            if not logged_in_customer:
                order_ref = self._extract_order_id(message)
                contact = deps.contact_details or {}
                lead = (
                    "Thank you for providing your name and email. "
                    if contact.get("email")
                    else ""
                )
                return {
                    "response": (
                        lead
                        + "for privacy and security reasons, I can only show order "
                        "details to the logged-in account that placed the order. "
                        + (
                            f"Please log into the account you used for order #{order_ref} "
                            "and ask me again — I'll pull up the details right away. "
                            if order_ref
                            else "I recommend checking your email for any order "
                            "confirmation or shipping updates. You can also log into "
                            "your account on the website to view your order status. "
                        )
                        + "If you're still having trouble, I can create a support "
                        "ticket for you. Would you like me to do that?"
                    ),
                    "agent_key": self.key,
                    "suggestions": list(self.GUEST_ORDER_SUGGESTIONS),
                    "tool_results": [],
                }
            # Explicit order number in the question → fetch THAT order and
            # verify it belongs to the logged-in account before showing it.
            order_id = self._extract_order_id(message)
            if order_id:
                detail = await self.run_tool(deps, "magento_order_get", {"order_id": order_id})
                if detail.ok:
                    order = detail.data.get("order", detail.data)
                    if not self._owned_by_customer(
                        order,
                        customer_id=str(logged_in_customer),
                        customer_email=deps.customer_email,
                    ):
                        return {
                            "response": (
                                "I can only show order details to the logged-in "
                                "account that placed the order, and this order "
                                "doesn't belong to your account. If you used a "
                                "different account at checkout, please log into "
                                "that one — or I can create a support ticket for you."
                            ),
                            "agent_key": self.key,
                            "suggestions": [
                                "Create support ticket",
                                "Talk to a human agent",
                                "Returns policy",
                            ],
                            "tool_results": [detail.to_state()],
                        }
                    notes = [f"Order details retrieved from the store: {json.dumps(order)}"]
                    notes.append(
                        "Customer identity is verified: this order belongs to the "
                        "logged-in account. Present the details as the customer's "
                        "own order — do not ask for their details again."
                    )
                    text, degraded = await self.respond(
                        deps,
                        history=state.get("history", []),
                        message=message,
                        tool_context_notes=notes,
                    )
                    if degraded:
                        items = ", ".join(
                            f"{i.get('name')} x{i.get('qty')}" for i in order.get("items", [])
                        )
                        text = (
                            f"Order {order.get('id')}: {order.get('status')} — "
                            f"{order.get('total')}"
                            + (f" ({items})" if items else "")
                            + " (retrieved from the store; the language model isn't "
                            "configured for fluent replies yet)"
                        )
                    return {
                        "response": text,
                        "agent_key": self.key,
                        "tool_results": [detail.to_state()],
                        "suggestions": (
                            [f"Cancel order {order.get('id')}"] if order.get("can_cancel") else []
                        )
                        + ["Returns policy", "Talk to a human agent"],
                        "degraded_reason": "llm_unavailable" if degraded else None,
                    }
                # Order not found → fall through to their recent orders.
            result = await self.run_tool(deps, "magento_order_list", {"limit": 5})
            if not result.ok:
                return await self._degrade(
                    deps, state, result, response_text=_format_tool_error(result)
                )
            orders: list[dict[str, Any]] = result.data.get("orders", [])
            if not orders:
                return {
                    "response": "I couldn't find any orders for that account.",
                    "agent_key": self.key,
                    "tool_results": [result.to_state()],
                }
            notes = [f"Orders retrieved from the store: {json.dumps(orders[:3])}"]
            notes.append(
                "Customer identity is verified: the customer is logged in and "
                "these orders belong to their own account. Present them as "
                "the customer's own orders — do not ask for their details again."
            )
        else:
            notes = None

        text, degraded = await self.respond(
            deps, history=state.get("history", []), message=message, tool_context_notes=notes
        )
        if degraded and intent == "order":
            # LLM unconfigured — summarize the real retrieved orders honestly.
            lines = [
                f"• Order {o['id']}: {o['status']} — {o['total']} ({o['created_at'][:10]})"
                for o in orders[:5]
            ]
            text = (
                "Here are your recent orders (retrieved from the store; the "
                "language model isn't configured for fluent replies yet):\n" + "\n".join(lines)
            )
        suggestions = []
        if intent == "order" and orders:
            first_id = str(orders[0].get("id") or orders[0].get("order_number") or "")
            suggestions = [
                *( [f"Cancel order {first_id}"] if first_id else [] ),
                "Returns policy",
                "Talk to a human agent",
            ]
        return {
            "response": text,
            "agent_key": self.key,
            "tool_results": [result.to_state()] if intent == "order" else [],
            "suggestions": suggestions,
            "degraded_reason": "llm_unavailable" if degraded else None,
        }

    @staticmethod
    def _owned_by_customer(
        order: dict[str, Any], *, customer_id: str, customer_email: str | None
    ) -> bool:
        """Ownership check for a fetched order (account id or checkout email).

        Guest-checkout orders placed with the logged-in customer's own email
        count as theirs; anything else is refused without disclosure.
        """
        owner_id = order.get("customer_id")
        if owner_id and str(owner_id) == str(customer_id):
            return True
        order_email = order.get("customer_email")
        if customer_email and order_email:
            return str(order_email).lower() == customer_email.lower()
        return False

    async def _cancel_flow(self, deps: AgentDeps, state: dict[str, Any]) -> dict[str, Any]:
        """Confirmation-gated cancellation: summarize first, execute on confirm."""
        message = state.get("message", "").lower()
        order_id = self._extract_order_id(state.get("message", ""))
        if order_id is None:
            return {
                "response": (
                    "I can help cancel an order. Could you share the order "
                    "number (for example #000000001)?"
                ),
                "agent_key": self.key,
                "degraded_reason": None,
            }
        if not any(w in message for w in ("confirm", "yes", "please cancel it")):
            return {
                "response": (
                    f"To confirm: you'd like to cancel order #{order_id}. The "
                    "refund will follow the store's refund policy. Reply "
                    '"confirm" to proceed or tell me if you\'d like to keep it.'
                ),
                "agent_key": self.key,
                "degraded_reason": None,
                "pending_confirmation": {
                    "tool": "magento_order_cancel",
                    "params": {"order_id": order_id},
                },
            }
        result = await self.run_tool(deps, "magento_order_cancel", {"order_id": order_id})
        if not result.ok:
            return await self._degrade(
                deps, state, result, response_text=_format_tool_error(result)
            )
        return {
            "response": f"Order #{order_id} has been cancelled. {result.data}",
            "agent_key": self.key,
            "tool_results": [result.to_state()],
        }

    @staticmethod
    def _extract_order_id(message: str) -> str | None:
        """Pull an order number like #123 or 'order 123'."""
        import re

        match = re.search(r"#?(\d{3,})", message)
        return match.group(1) if match else None

    async def _degrade(
        self,
        deps: AgentDeps,
        state: dict[str, Any],
        result: ToolResult,
        *,
        response_text: str,
    ) -> dict[str, Any]:
        """Structured degradation path for failed tool runs."""
        logger.info("agent.degraded", agent=self.key, tool_error=result.error_code)
        return {
            "response": response_text,
            "agent_key": self.key,
            "tool_results": [result.to_state()],
            "degraded_reason": result.error_code,
        }


class ProductAgent(BaseAgent):
    """Product search, details, availability, recommendations, comparison."""

    key = "product_agent"
    allowed_tools = {
        "magento_product_search",
        "magento_product_get",
        "magento_category_search",
        "magento_inventory_check",
    }
    default_response = (
        "I can help you find products. Product search needs the store catalog "
        "integration to be configured — an administrator can connect it in the "
        "admin dashboard."
    )

    # Search terms stripped from the user message for the deterministic
    # (no-LLM) catalog query — a LIKE search with filler words matches nothing.
    _SEARCH_STOPWORDS = frozenset(
        {
            "a",
            "all",
            "an",
            "and",
            "any",
            "are",
            "available",
            "best",
            "buy",
            "can",
            "catalog",
            "categories",
            "category",
            "cheapest",
            "do",
            "find",
            "for",
            "found",
            "get",
            "have",
            "help",
            "i",
            "in",
            "is",
            "list",
            "looking",
            "me",
            "my",
            "need",
            "of",
            "on",
            "please",
            "price",
            "product",
            "products",
            "recommend",
            "recommendation",
            "search",
            "sell",
            "show",
            "some",
            "stock",
            "the",
            "to",
            "under",
            "want",
            "what",
            "which",
            "with",
            "you",
            "your",
            "there",
            "does",
            "much",
            "how",
            "about",
        }
    )

    @classmethod
    def _search_query(cls, message: str) -> str:
        """Extract catalog search terms from a natural-language product request."""
        words = [word.strip(".,!?;:'\"()") for word in message.lower().split()]
        keywords = [w for w in words if w and w not in cls._SEARCH_STOPWORDS]
        if not keywords:
            return message.strip()
        return " ".join(keywords[:6])

    # Magento-style SKU (e.g. ELC-HP-001, ACC-CABLE-2M) → direct details lookup.
    _SKU_RE = re.compile(r"\b[A-Z]{2,5}(?:-[A-Z0-9]+){1,4}\b")

    _CATEGORY_HINTS = ("category", "under", "in the", "from the")

    async def _product_search(self, deps: AgentDeps, message: str) -> Any:
        """Category-aware catalog search.

        1. If the message names a category ("electronics", "headphones"),
           resolve it via magento_category_search and filter by its ids.
        2. Otherwise (or when no category matches) fall back to a name search,
           retrying with individual keywords when the full phrase misses.
        """
        lowered = message.lower()
        category_used = False
        if any(hint in lowered for hint in self._CATEGORY_HINTS):
            category_result = await self.run_tool(
                deps,
                "magento_category_search",
                {"query": self._search_query(message)},
            )
            categories: list[dict[str, Any]] = (
                (category_result.data or {}).get("categories", []) if category_result.ok else []
            )
            if categories:
                category_used = True
                result = await self.run_tool(
                    deps,
                    "magento_product_search",
                    {
                        "query": "",
                        "category_ids": categories[0]["category_ids"],
                        "limit": 5,
                    },
                )
                if result.ok and (result.data or {}).get("count", 0) > 0:
                    return result

        result = await self.run_tool(
            deps,
            "magento_product_search",
            {"query": self._search_query(message), "limit": 5},
        )
        if result.ok and (result.data or {}).get("count", 0) == 0 and not category_used:
            # Token fallback: try each meaningful keyword separately (the full
            # phrase often contains filler the LIKE match cannot hit).
            keywords = [word for word in self._search_query(message).split() if len(word) > 2]
            for keyword in keywords:
                retry = await self.run_tool(
                    deps,
                    "magento_product_search",
                    {"query": keyword, "limit": 5},
                )
                if retry.ok and (retry.data or {}).get("count", 0) > 0:
                    return retry
        return result

    async def run(self, deps: AgentDeps, state: dict[str, Any]) -> dict[str, Any]:
        """Answer product questions autonomously: SKU → details, else search."""
        message = state.get("message", "")
        sku_match = self._SKU_RE.search(message.upper())

        # Explicit SKU in the question → direct details lookup (no guessing).
        if sku_match:
            detail = await self.run_tool(deps, "magento_product_get", {"sku": sku_match.group(0)})
            if detail.ok:
                product = detail.data.get("product", detail.data)
                text, degraded = await self.respond(
                    deps,
                    history=state.get("history", []),
                    message=message,
                    tool_context_notes=[f"Product details: {json.dumps(product)}"],
                )
                if degraded:
                    return {
                        "response": self._format_product(product),
                        "agent_key": self.key,
                        "tool_results": [detail.to_state()],
                        "degraded_reason": "llm_unavailable",
                    }
                return {
                    "response": text,
                    "agent_key": self.key,
                    "tool_results": [detail.to_state()],
                }
            # SKU not found — fall through to a search so close names still hit.

        result = await self._product_search(deps, message)
        if not result.ok:
            text = _format_tool_error(result)
            return {
                "response": text,
                "agent_key": self.key,
                "tool_results": [result.to_state()],
                "degraded_reason": result.error_code,
            }

        products: list[dict[str, Any]] = (result.data or {}).get("products", [])
        notes = [f"Catalog results: {result.data}"]

        # Autonomous enrichment: stock check on the best match when asked
        # about availability (second tool call, no extra round-trip for the user).
        lowered = message.lower()
        if products and any(word in lowered for word in ("stock", "available", "availability")):
            top_sku = products[0].get("sku")
            if top_sku:
                inventory = await self.run_tool(deps, "magento_inventory_check", {"sku": top_sku})
                if inventory.ok:
                    notes.append(f"Inventory for {top_sku}: {inventory.data}")

        text, degraded = await self.respond(
            deps,
            history=state.get("history", []),
            message=message,
            tool_context_notes=notes,
        )
        if degraded:
            if products:
                lines = [
                    f"• {p['name']} ({p['sku']}): ${p['price']} — "
                    + ("in stock" if p.get("in_stock") else "out of stock")
                    for p in products[:5]
                ]
                text = (
                    "Here's what I found in the catalog (retrieved from the "
                    "store; the language model isn't configured for fluent "
                    "replies yet):\n" + "\n".join(lines)
                )
            elif (result.data or {}).get("count") == 0:
                text = "I couldn't find any products matching that in the catalog."
        return {
            "response": text,
            "agent_key": self.key,
            "tool_results": [result.to_state()],
            "degraded_reason": "llm_unavailable" if degraded else None,
        }

    @staticmethod
    def _format_product(product: dict[str, Any]) -> str:
        """Deterministic single-product answer (no-LLM path)."""
        name = product.get("name", product.get("sku", "Product"))
        price = product.get("price")
        stock = "in stock" if product.get("in_stock") else "out of stock"
        price_text = f" ${price}" if price is not None else ""
        return f"{name}:{price_text} — {stock}"


class PolicyAgent(BaseAgent):
    """RAG-grounded policy answers with citations (fail closed)."""

    key = "policy_agent"
    allowed_tools = {"kb_retrieve"}
    default_response = (
        "I can answer questions about policies and FAQs. The knowledge base "
        "isn't configured yet, so I can't retrieve the exact policy text — an "
        "administrator can upload policy documents in the admin dashboard."
    )

    async def run(self, deps: AgentDeps, state: dict[str, Any]) -> dict[str, Any]:
        """Retrieve, then answer strictly from context with citations."""
        message = state.get("message", "")
        retrieval = await self.run_tool(deps, "kb_retrieve", {"query": message})
        if not retrieval.ok:
            return {
                "response": _format_tool_error(retrieval),
                "agent_key": self.key,
                "tool_results": [retrieval.to_state()],
                "degraded_reason": retrieval.error_code,
            }
        chunks: list[dict[str, Any]] = retrieval.data.get("chunks", [])
        if not chunks:
            return {
                "response": (
                    "I couldn't find anything in the knowledge base about "
                    "that. Would you like me to create a support ticket so a "
                    "human can answer precisely?"
                ),
                "agent_key": self.key,
                "tool_results": [retrieval.to_state()],
                "degraded_reason": "no_relevant_context",
            }
        context_text = "\n\n".join(c["content"][:500] for c in chunks)
        citations = [
            {"document": c["document_title"], "chunk_index": c["chunk_index"], "score": c["score"]}
            for c in chunks[:3]
        ]
        notes = [
            "Answer ONLY using the retrieved context below.",
            "Cite sources as [document, chunk N].",
            f"Retrieved context:\n{context_text}",
        ]
        text, degraded = await self.respond(
            deps,
            history=state.get("history", []),
            message=message,
            tool_context_notes=notes,
        )
        if degraded:
            # LLM unconfigured but retrieval worked — answer from the actual
            # retrieved policy text (never fabricated).
            text = (
                "Here's what our knowledge base says (language model not "
                f"configured for fluent answers yet):\n\n{chunks[0]['content'][:600]}"
            )
        return {
            "response": text,
            "agent_key": self.key,
            "citations": citations,
            "tool_results": [retrieval.to_state()],
            "degraded_reason": "llm_unavailable_answer_from_context" if degraded else None,
        }


class SupportAgent(BaseAgent):
    """Technical support, troubleshooting, ticket creation."""

    key = "support_agent"
    allowed_tools = {"ticket_create", "conversation_summarize"}
    default_response = (
        "I'm here to help troubleshoot. I couldn't resolve this automatically "
        "— would you like me to create a support ticket so a human can pick "
        "this up?"
    )

    async def run(self, deps: AgentDeps, state: dict[str, Any]) -> dict[str, Any]:
        """Offer a ticket when unresolvable; create it on request."""
        message = state.get("message", "")
        lowered = message.lower()
        wants_ticket = any(w in lowered for w in ("ticket", "human", "support", "help me"))
        # Detail-submission turns (structured form) resume ticket creation.
        resuming_details = state.get("intent_method") == "override"
        if wants_ticket or resuming_details:
            contact = deps.contact_details or {}
            logged_in = bool(deps.customer_id or state.get("customer_id"))
            if not logged_in and not contact.get("email"):
                # Guests: collect contact details via the structured form so
                # the support team can reach them (never for order access).
                fields = [
                    f for f in detail_form_spec(["name", "email"]) if not contact.get(f["key"])
                ]
                labels = " and ".join(f["label"].lower() for f in fields)
                return {
                    "response": (
                        f"Happy to create a support ticket. I just need your {labels} "
                        "so the team can follow up with you:"
                    ),
                    "agent_key": self.key,
                    "intent": state.get("intent", "support"),
                    "required_details": fields,
                    "suggestions": [],
                    "tool_results": [],
                }
            summary_result = await self.run_tool(
                deps,
                "conversation_summarize",
                {"messages": self._history_texts(state)},
            )
            description = summary_result.data.get("summary", "")
            if contact:
                description = (
                    f"Customer contact: {contact.get('name', '')} "
                    f"<{contact.get('email', '')}>\n\n{description}"
                ).strip()
            ticket_result = await self.run_tool(
                deps,
                "ticket_create",
                {
                    "title": self._ticket_title(state),
                    "description": description,
                    "severity": "normal",
                    "team": "customer_support",
                },
            )
            if ticket_result.ok:
                return {
                    "response": (
                        f"I've created support ticket #{ticket_result.data['ticket_id'][:8]} "
                        "— a human agent will follow up with you. Anything else "
                        "I can help with?"
                    ),
                    "agent_key": self.key,
                    "suggestions": ["What is your return policy?", "Shipping information"],
                    "tool_results": [ticket_result.to_state()],
                }
            return {
                "response": _format_tool_error(ticket_result),
                "agent_key": self.key,
                "tool_results": [ticket_result.to_state()],
                "degraded_reason": ticket_result.error_code,
            }
        text, degraded = await self.respond(deps, history=state.get("history", []), message=message)
        return {
            "response": text,
            "agent_key": self.key,
            "degraded_reason": "llm_unavailable" if degraded else None,
        }

    @staticmethod
    def _history_texts(state: dict[str, Any]) -> list[str]:
        """Message contents for summarization."""
        return [m["content"] for m in state.get("history", [])[-10:]] + [state.get("message", "")]

    @staticmethod
    def _ticket_title(state: dict[str, Any]) -> str:
        """Short ticket title from the customer message."""
        message: str = state.get("message", "Support request")
        return message[:80]


class EscalationAgent(BaseAgent):
    """Unresolved-request handling: summarize, ticket, human handoff."""

    key = "escalation_agent"
    allowed_tools = {"ticket_create", "conversation_summarize"}
    default_response = (
        "I'm sorry we couldn't resolve this. I've noted the conversation and "
        "will hand it to a human agent."
    )

    async def run(self, deps: AgentDeps, state: dict[str, Any]) -> dict[str, Any]:
        """Always terminates in a ticket + handoff."""
        summary_result = await self.run_tool(
            deps, "conversation_summarize", {"messages": self._texts(state)}
        )
        ticket_result = await self.run_tool(
            deps,
            "ticket_create",
            {
                "title": "Escalated conversation",
                "description": summary_result.data.get("summary", ""),
                "severity": "high",
                "team": "customer_support",
            },
        )
        if ticket_result.ok:
            return {
                "response": (
                    "I've escalated this conversation to our human support "
                    f"team (ticket #{ticket_result.data['ticket_id'][:8]}). "
                    "They'll review everything we discussed and get back to you."
                ),
                "agent_key": self.key,
                "tool_results": [summary_result.to_state(), ticket_result.to_state()],
                "escalated": True,
            }
        return {
            "response": (
                "I tried to escalate this conversation but couldn't create the "
                "ticket right now. Please try again shortly."
            ),
            "agent_key": self.key,
            "tool_results": [ticket_result.to_state()],
            "escalated": True,
            "degraded_reason": ticket_result.error_code,
        }

    @staticmethod
    def _texts(state: dict[str, Any]) -> list[str]:
        """Full conversation text for the summary."""
        return [m["content"] for m in state.get("history", [])] + [state.get("message", "")]
