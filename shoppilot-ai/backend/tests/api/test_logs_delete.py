"""Tool-execution log delete + bulk delete tests."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

from httpx import AsyncClient


async def _seed_log(client: AsyncClient, *, tool: str, ok: bool) -> str:
    """Produce a tool-execution row through the agent tool path."""
    with patch("app.ai.agents.BaseAgent.respond") as respond:
        respond.return_value = ("Test reply.", True)
        with patch("app.ai.orchestration.llm_client.LLMClient.available") as avail:
            avail.return_value = False
            resp = await client.post(
                "/api/v1/chat",
                json={"message": "Recommend headphones", "session_id": f"logseed-{tool}-{ok}"},
            )
    assert resp.status_code == 200, resp.text
    rows = (await client.get("/api/v1/logs/tool-executions?page=1&page_size=1")).json()["items"]
    return rows[0]["id"]


async def test_delete_and_bulk_delete_logs(
    client: AsyncClient, tenant_admin: dict[str, Any]
) -> None:
    id_a = await _seed_log(client, tool="a", ok=True)
    id_b = await _seed_log(client, tool="b", ok=False)

    resp = await client.delete(f"/api/v1/logs/tool-executions/{id_a}")
    assert resp.status_code == 204, resp.text
    ids = [
        item["id"]
        for item in (await client.get("/api/v1/logs/tool-executions?page=1&page_size=100")).json()[
            "items"
        ]
    ]
    assert id_a not in ids and id_b in ids

    resp = await client.post("/api/v1/logs/tool-executions/delete-bulk", json={"ids": [id_b]})
    assert resp.status_code == 200 and resp.json()["deleted"] == 1
    ids = [
        item["id"]
        for item in (await client.get("/api/v1/logs/tool-executions?page=1&page_size=100")).json()[
            "items"
        ]
    ]
    assert id_b not in ids

    # Invalid id rejected.
    resp = await client.post("/api/v1/logs/tool-executions/delete-bulk", json={"ids": ["nope"]})
    assert resp.status_code == 422 or resp.json()["error"]["code"] == "validation_error"


async def test_tool_execution_log_exposes_input_and_output(
    client: AsyncClient, tenant_admin: dict[str, Any]
) -> None:
    """The audit trail returns both the request payload and the response data."""
    await _seed_log(client, tool="io", ok=True)
    items = (await client.get("/api/v1/logs/tool-executions?page=1&page_size=1")).json()["items"]
    assert items, "expected at least one seeded tool-execution row"
    row = items[0]
    assert isinstance(row["input"], dict) and row["input"]
    assert "output" in row  # failed run → empty response payload, error in error_message
    assert row["output"] == {}
    assert row["error_message"]
