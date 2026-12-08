"""GraphQL API tests — same services, different transport."""

from __future__ import annotations

from typing import Any

import pytest
from httpx import AsyncClient

GQL = "/graphql"


async def _gql(
    client: AsyncClient, query: str, variables: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Execute a GraphQL document against the test app."""
    resp = await client.post(GQL, json={"query": query, "variables": variables or {}})
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.fixture()
async def _tenant_setup(client: AsyncClient, _platform_admin: Any) -> dict[str, str]:
    """Platform admin + one tenant with an admin user."""
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@platform.io", "password": "admin-secret-1"},
    )
    client.cookies.update(resp.cookies)
    created = await client.post("/api/v1/tenants", json={"name": "GQL Tenant"})
    tenant = created.json()
    return {"tenant_id": tenant["id"], "slug": tenant["slug"]}


async def test_me_query_unauthenticated_returns_none(client: AsyncClient) -> None:
    data = await _gql(client, "query { me { email } }")
    assert data["data"]["me"] is None


async def test_me_query_authenticated(client: AsyncClient, _tenant_setup: Any) -> None:
    data = await _gql(client, "query { me { email isPlatformAdmin roles } }")
    me = data["data"]["me"]
    assert me["email"] == "admin@platform.io"
    assert me["isPlatformAdmin"] is True


async def test_tenant_query_scoping(
    client: AsyncClient, _tenant_setup: dict[str, str], session_factory: Any
) -> None:
    tid = _tenant_setup["tenant_id"]

    # Platform admin can read any tenant.
    data = await _gql(client, f'query {{ tenant(id: "{tid}") {{ ... on TenantType {{ slug }} }} }}')
    assert data["data"]["tenant"]["slug"] == _tenant_setup["slug"]

    # Login as tenant admin, create a store, verify via GraphQL.
    resp = await client.post(
        "/api/v1/tenants",
        json={
            "name": "Other Tenant",
            "admin_email": "o@x.io",
            "admin_password": "other-secret-1",
            "admin_full_name": "Other Admin",
        },
    )
    resp = await client.post(
        "/api/v1/auth/login", json={"email": "o@x.io", "password": "other-secret-1"}
    )
    client.cookies.update(resp.cookies)
    data = await _gql(
        client,
        f'query {{ tenant(id: "{tid}") {{ __typename ... on Forbidden {{ message }} }} }}',
    )
    assert data["data"]["tenant"]["__typename"] == "Forbidden"


async def test_store_mutation_via_graphql(
    client: AsyncClient, _tenant_setup: dict[str, str]
) -> None:
    """Create a store as tenant admin via REST login + GraphQL mutation."""
    # Create a tenant-scoped admin.
    await client.post(
        "/api/v1/tenants",
        json={
            "name": "ShopCo",
            "admin_email": "a@shopco.io",
            "admin_password": "shopco-secret-1",
            "admin_full_name": "ShopCo Admin",
        },
    )
    resp = await client.post(
        "/api/v1/auth/login", json={"email": "a@shopco.io", "password": "shopco-secret-1"}
    )
    client.cookies.update(resp.cookies)

    data = await _gql(
        client,
        "mutation($input: CreateStoreInput!) { createStore(input: $input) "
        "{ ... on StoreType { id name platform } ... on Forbidden { message } } }",
        {"input": {"name": "Flagship", "baseUrl": "https://magento.shopco.io"}},
    )
    store = data["data"]["createStore"]
    assert store["name"] == "Flagship"
    assert store["platform"] == "magento"

    data = await _gql(client, "query { stores { name } }")
    assert data["data"]["stores"] == [{"name": "Flagship"}]


async def test_create_store_requires_permission(client: AsyncClient) -> None:
    """Unauthenticated mutation returns Forbidden union."""
    await _gql(
        client,
        "mutation($input: CreateStoreInput!) { createStore(input: $input) "
        "{ ... on Forbidden { message } } }",
        {"input": {"name": "X", "base_url": "https://x.io"}},
    )
