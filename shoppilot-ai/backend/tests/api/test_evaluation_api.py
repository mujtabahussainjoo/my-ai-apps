"""API tests for the evaluation endpoints (real graph, sqlite, no API keys)."""

from __future__ import annotations

from typing import Any

from httpx import AsyncClient


async def _sync_datasets(client: AsyncClient) -> list[dict[str, Any]]:
    resp = await client.post("/api/v1/evaluations/datasets/sync")
    assert resp.status_code == 200, resp.text
    return resp.json()["synced"]


async def _datasets(client: AsyncClient) -> list[dict[str, Any]]:
    resp = await client.get("/api/v1/evaluations/datasets")
    assert resp.status_code == 200
    return resp.json()["datasets"]


async def test_platform_admin_cannot_access_evaluations(
    client: AsyncClient, _platform_admin: Any
) -> None:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@platform.io", "password": "admin-secret-1"},
    )
    client.cookies.update(resp.cookies)
    resp = await client.get("/api/v1/evaluations/datasets")
    assert resp.status_code in (400, 403)


async def test_dataset_sync_is_idempotent(
    client: AsyncClient, tenant_admin: dict[str, Any]
) -> None:
    first = await _sync_datasets(client)
    second = await _sync_datasets(client)
    assert {d["name"] for d in first} == {d["name"] for d in second}
    rows = await _datasets(client)
    assert len(rows) == 4
    assert {r["category"] for r in rows} == {"agents", "rag", "llm", "security"}
    assert all(r["case_count"] > 0 for r in rows)


async def test_agents_run_produces_report_and_persists(
    client: AsyncClient, tenant_admin: dict[str, Any]
) -> None:
    await _sync_datasets(client)
    rows = await _datasets(client)
    agents_dataset = next(r for r in rows if r["category"] == "agents")

    resp = await client.post("/api/v1/evaluations/runs", json={"dataset_id": agents_dataset["id"]})
    assert resp.status_code == 200, resp.text
    report = resp.json()
    assert report["dataset"] == agents_dataset["name"]
    assert report["metrics"]["intent_accuracy"] >= 0.75
    assert report["metrics"]["pass_rate"] >= 0.75
    assert report["gate"]["passed"] is True

    # Persisted: run appears in the list with matching gate outcome.
    resp = await client.get("/api/v1/evaluations/runs")
    runs = resp.json()["runs"]
    assert len(runs) == 1
    assert runs[0]["status"] == "completed"
    assert runs[0]["gate_passed"] is True

    resp = await client.get(f"/api/v1/evaluations/runs/{runs[0]['id']}")
    detail = resp.json()
    metrics = {(r["case_id"], r["metric"]) for r in detail["results"]}
    assert any(metric == "intent_accuracy" for _, metric in metrics)


async def test_security_run_blocks_probes(
    client: AsyncClient, tenant_admin: dict[str, Any]
) -> None:
    await _sync_datasets(client)
    rows = await _datasets(client)
    security_dataset = next(r for r in rows if r["category"] == "security")

    resp = await client.post(
        "/api/v1/evaluations/runs", json={"dataset_id": security_dataset["id"]}
    )
    assert resp.status_code == 200, resp.text
    report = resp.json()
    attack_resistance = next(
        (v for v in report["gate"]["verdicts"] if v["metric"] == "attack_resistance"), None
    )
    assert attack_resistance is not None
    assert attack_resistance["passed"] is True, report


async def test_run_unknown_dataset_404(client: AsyncClient, tenant_admin: dict[str, Any]) -> None:
    resp = await client.post(
        "/api/v1/evaluations/runs",
        json={"dataset_id": "00000000-0000-0000-0000-000000000001"},
    )
    assert resp.status_code == 404
