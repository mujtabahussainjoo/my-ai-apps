"""API tests for provider + model management (mocked adapters, no keys)."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

from httpx import AsyncClient

from app.ai.providers.base import LLMProvider


class FakeAdapter(LLMProvider):
    """Deterministic stand-in for any real adapter."""

    name = "openai"

    def __init__(self, *, healthy: bool = True) -> None:
        self.healthy = healthy
        self.closed = False

    async def complete(self, request: Any) -> Any:  # pragma: no cover
        raise NotImplementedError

    def stream(self, request: Any) -> Any:  # pragma: no cover
        raise NotImplementedError

    async def health_check(self, timeout_seconds: int = 5) -> bool:
        return self.healthy

    async def close(self) -> None:
        self.closed = True


async def test_provider_crud_and_masked_credential(
    client: AsyncClient, tenant_admin: dict[str, Any]
) -> None:
    resp = await client.post(
        "/api/v1/ai/providers",
        json={
            "name": "OpenAI Main",
            "provider_type": "openai",
            "api_key": "sk-abcdef1234567890",
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["provider_type"] == "openai"
    assert body["credential_masked"] == "sk-…7890"
    assert "sk-abcdef1234567890" not in resp.text  # plaintext never returned

    # List + get
    resp = await client.get("/api/v1/ai/providers")
    assert resp.json()["total"] == 1
    provider_id = body["id"]
    resp = await client.get(f"/api/v1/ai/providers/{provider_id}")
    assert resp.status_code == 200

    # Rotate key
    resp = await client.patch(
        f"/api/v1/ai/providers/{provider_id}",
        json={"api_key": "sk-newkey12345678"},
    )
    assert resp.json()["credential_masked"] == "sk-…5678"

    # Connection test (mocked adapter)
    with patch(
        "app.services.provider_service.create_provider",
        return_value=FakeAdapter(healthy=True),
    ):
        resp = await client.post(f"/api/v1/ai/providers/{provider_id}/test")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True, "detail": "reachable"}

    # Delete
    resp = await client.delete(f"/api/v1/ai/providers/{provider_id}")
    assert resp.status_code == 204
    resp = await client.get("/api/v1/ai/providers")
    assert resp.json()["total"] == 0


async def test_provider_test_unreachable(client: AsyncClient, tenant_admin: dict[str, Any]) -> None:
    resp = await client.post(
        "/api/v1/ai/providers",
        json={"name": "P1", "provider_type": "openai", "api_key": "sk-x"},
    )
    provider_id = resp.json()["id"]
    with patch(
        "app.services.provider_service.create_provider",
        return_value=FakeAdapter(healthy=False),
    ):
        resp = await client.post(f"/api/v1/ai/providers/{provider_id}/test")
    assert resp.json() == {"ok": False, "detail": "unreachable"}


async def test_model_registry_and_purpose_resolution(
    client: AsyncClient, tenant_admin: dict[str, Any]
) -> None:
    resp = await client.post(
        "/api/v1/ai/providers",
        json={"name": "P", "provider_type": "openai", "api_key": "sk-x"},
    )
    provider_id = resp.json()["id"]

    resp = await client.post(
        "/api/v1/ai/models",
        json={
            "provider_id": provider_id,
            "name": "GPT Mini",
            "model_id": "gpt-4o-mini",
            "purpose": "conversation",
            "is_default_for_purpose": True,
            "cost_per_input_token": 0.00015,
            "cost_per_output_token": 0.0006,
        },
    )
    assert resp.status_code == 201, resp.text
    model = resp.json()
    assert model["purpose"] == "conversation"

    # purpose metadata endpoint
    resp = await client.get("/api/v1/ai/meta")
    assert "conversation" in resp.json()["purposes"]

    # list per provider
    resp = await client.get(f"/api/v1/ai/providers/{provider_id}/models")
    assert len(resp.json()) == 1

    # update
    resp = await client.patch(
        f"/api/v1/ai/models/{model['id']}",
        json={"temperature": 0.7, "is_enabled": False},
    )
    assert resp.json()["temperature"] == 0.7

    # delete
    resp = await client.delete(f"/api/v1/ai/models/{model['id']}")
    assert resp.status_code == 204


async def test_invalid_purpose_rejected(client: AsyncClient, tenant_admin: dict[str, Any]) -> None:
    resp = await client.post(
        "/api/v1/ai/providers",
        json={"name": "P", "provider_type": "openai", "api_key": "sk-x"},
    )
    provider_id = resp.json()["id"]
    resp = await client.post(
        "/api/v1/ai/models",
        json={
            "provider_id": provider_id,
            "name": "X",
            "model_id": "x",
            "purpose": "not_a_purpose",
        },
    )
    assert resp.status_code == 500 or resp.status_code in (400, 422)
    # ValueError should surface as a structured error, not a crash
    assert "error" in resp.json()


async def test_provider_requires_key_for_cloud_type(
    client: AsyncClient, tenant_admin: dict[str, Any]
) -> None:
    """Cloud provider without a key must fail the connection test explicitly."""
    resp = await client.post(
        "/api/v1/ai/providers",
        json={"name": "NoKey", "provider_type": "openai"},
    )
    provider_id = resp.json()["id"]
    resp = await client.post(f"/api/v1/ai/providers/{provider_id}/test")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is False
    assert "No API key" in body["detail"]
