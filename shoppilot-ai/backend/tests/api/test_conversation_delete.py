"""Conversation delete + soft-delete visibility tests."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

from httpx import AsyncClient


async def _seed_conversation(client: AsyncClient, session_id: str) -> str:
    """Create a conversation through the chat API (deterministic fallback path)."""
    with patch("app.ai.orchestration.graph.IntentClassifier.classify") as classify:
        classify.return_value = type(
            "R", (), {"intent": "other", "confidence": 0.3, "method": "rules"}
        )()
        with patch("app.ai.agents.BaseAgent.respond") as respond:
            respond.return_value = ("Test reply.", True)
            with patch("app.ai.orchestration.llm_client.LLMClient.available") as avail:
                avail.return_value = False
                resp = await client.post(
                    "/api/v1/chat",
                    json={"message": "hello", "session_id": session_id},
                )
    assert resp.status_code == 200, resp.text
    return resp.json()["conversation_id"]


async def test_delete_conversation_hides_from_list(
    client: AsyncClient, tenant_admin: dict[str, Any]
) -> None:
    conversation_id = await _seed_conversation(client, "del-test-1")

    resp = await client.delete(f"/api/v1/conversations/{conversation_id}")
    assert resp.status_code == 204, resp.text

    # Removed from the list.
    resp = await client.get("/api/v1/conversations?page=1&page_size=100")
    sessions = [item["session_id"] for item in resp.json()["items"]]
    assert "del-test-1" not in sessions

    # Detail lookup now 404s.
    resp = await client.get(f"/api/v1/conversations/{conversation_id}")
    assert resp.status_code == 404


async def test_delete_unknown_conversation_404(
    client: AsyncClient, tenant_admin: dict[str, Any]
) -> None:
    resp = await client.delete("/api/v1/conversations/00000000-0000-0000-0000-000000000009")
    assert resp.status_code == 404


async def test_bulk_delete_removes_selected_only(
    client: AsyncClient, tenant_admin: dict[str, Any]
) -> None:
    id_a = await _seed_conversation(client, "bulk-test-a")
    id_b = await _seed_conversation(client, "bulk-test-b")
    await _seed_conversation(client, "bulk-test-c")

    resp = await client.post(
        "/api/v1/conversations/delete-bulk",
        json={"ids": [id_a, id_b, "00000000-0000-0000-0000-000000000001"]},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["deleted"] == 2
    assert body["requested"] == 3

    sessions = [
        item["session_id"]
        for item in (await client.get("/api/v1/conversations?page=1&page_size=100")).json()["items"]
    ]
    assert "bulk-test-a" not in sessions
    assert "bulk-test-b" not in sessions
    assert "bulk-test-c" in sessions

    # Idempotent: deleting again is a no-op count.
    resp = await client.post("/api/v1/conversations/delete-bulk", json={"ids": [id_a, id_b]})
    assert resp.json()["deleted"] == 0
