"""Runtime agent instruction loading.

Priority: DB ``agent_configs`` (admin-dashboard editable) → ``config/agents``
Markdown definitions → built-in defaults. Agents are configurable, never
hardcoded.
"""

from __future__ import annotations

import re
from pathlib import Path

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import AgentConfig

logger = structlog.get_logger(__name__)

CONFIG_DIR = Path(__file__).resolve().parents[4] / "config" / "agents"
AGENT_KEYS = (
    "order_agent",
    "product_agent",
    "policy_agent",
    "support_agent",
    "escalation_agent",
    "orchestrator",
)

_BUILTIN_INSTRUCTIONS: dict[str, str] = {
    "order_agent": (
        "Resolve order questions. Verify ownership. For cancellations and returns, "
        "summarize the impact and require explicit confirmation. Never promise refund "
        "timings beyond retrieved policy. Degrade honestly when the store integration "
        "is unavailable and offer escalation."
    ),
    "product_agent": (
        "Search the catalog with structured filters. Never invent SKUs, prices or "
        "stock. Justify recommendations with attribute-based reasons. Degrade honestly "
        "when the catalog is unreachable."
    ),
    "policy_agent": (
        "Answer only from retrieved knowledge-base context with citations. Say when "
        "retrieval confidence is low and offer escalation. Never guess policies."
    ),
    "support_agent": (
        "Diagnose with clarifying questions. Use troubleshooting guides when available. "
        "Create a ticket proactively when a human is needed, summarizing the conversation."
    ),
    "escalation_agent": (
        "Summarize the conversation objectively (issue, actions taken, blockers, "
        "sentiment), create the ticket, hand off to a human, and stop AI troubleshooting."
    ),
    "orchestrator": (
        "Classify intent, route to exactly one specialist agent, enforce guardrails and "
        "escalate when turns are unresolved or the customer asks for a human."
    ),
}


async def load_instructions(db: AsyncSession, agent_key: str) -> str:
    """Instructions for an agent (DB config → file → builtin)."""
    row = (
        await db.execute(
            select(AgentConfig).where(
                AgentConfig.key == agent_key, AgentConfig.is_enabled.is_(True)
            )
        )
    ).scalar_one_or_none()
    if row is not None and row.instructions:
        return row.instructions
    from_file = _from_markdown(agent_key)
    if from_file:
        return from_file
    return _BUILTIN_INSTRUCTIONS.get(agent_key, "")


def _from_markdown(agent_key: str) -> str:
    """Extract the ``## Instructions`` section from the agent definition file."""
    path = CONFIG_DIR / f"{agent_key}.md"
    if not path.exists():
        return ""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        logger.warning("agents.instruction_file_unreadable", file=str(path))
        return ""
    match = re.search(r"## Instructions\n(.*?)(?=\n## |\Z)", text, re.DOTALL)
    if not match:
        return ""
    return re.sub(r"^\d+\.\s*", "- ", match.group(1), flags=re.MULTILINE).strip()
