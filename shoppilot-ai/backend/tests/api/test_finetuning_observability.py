"""Fine-tuning + observability endpoint tests."""

from __future__ import annotations

import uuid
from typing import Any

from httpx import AsyncClient


async def test_finetuning_export_and_run_tracking(
    client: AsyncClient, tenant_admin: dict[str, Any]
) -> None:
    # Export a dataset (test DB has some conversations from other tests).
    resp = await client.post("/api/v1/finetuning/datasets/export", json={"limit": 50})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["path"].endswith(".jsonl")
    assert body["records"] >= 1
    assert "conversations" in body["sources"]

    # Listed.
    resp = await client.get("/api/v1/finetuning/datasets")
    assert resp.status_code == 200
    paths = [d["path"] for d in resp.json()["datasets"]]
    assert body["path"] in paths

    # Register → list → update → delete a run.
    resp = await client.post(
        "/api/v1/finetuning/runs",
        json={
            "name": "support-v1",
            "base_model": "gpt-4o-mini-2024-07-18",
            "provider": "openai",
            "dataset": body["path"],
        },
    )
    assert resp.status_code == 200, resp.text
    run = resp.json()
    assert run["status"] == "registered"

    resp = await client.patch(
        f"/api/v1/finetuning/runs/{run['id']}",
        json={"status": "succeeded", "external_job_id": "ftjob-1"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "succeeded"

    resp = await client.delete(f"/api/v1/finetuning/runs/{run['id']}")
    assert resp.status_code == 204

    resp = await client.get("/api/v1/finetuning/runs")
    ids = [r["id"] for r in resp.json()["runs"]]
    assert run["id"] not in ids


async def test_finetuning_invalid_ids_rejected(
    client: AsyncClient, tenant_admin: dict[str, Any]
) -> None:
    resp = await client.patch("/api/v1/finetuning/runs/doesnotexist", json={"status": "training"})
    assert resp.status_code == 404


async def test_observability_snapshot(client: AsyncClient, tenant_admin: dict[str, Any]) -> None:
    resp = await client.get("/api/v1/observability/snapshot")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    names = {f["name"] for f in body["families"]}
    assert "http_requests_total" in names
    assert "chat_turns_total" in names
    assert body["health"]["database"] == "ok"


async def test_platform_admin_needs_tenant_context(
    client: AsyncClient, _platform_admin: Any
) -> None:
    await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@platform.io", "password": "admin-secret-1"},
    )
    resp = await client.get("/api/v1/finetuning/datasets")
    assert resp.status_code in (400, 403)
    resp = await client.post("/api/v1/finetuning/datasets/export", json={"limit": 10})
    assert resp.status_code in (400, 403)
    _ = uuid.uuid4()
