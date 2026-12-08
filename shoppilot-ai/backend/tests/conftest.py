"""Shared test fixtures: SQLite database + app factory with overridden DI."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.main import create_app
from app.services.auth_service import AuthService
from database.base import Base
from database.session import get_db


@pytest.fixture()
def settings(tmp_path: Any) -> Settings:
    """Test settings (no secrets required in development mode)."""
    return Settings(
        app_env="development",
        log_json_format=True,
        cors_origins=["http://test"],
        database_url="sqlite+aiosqlite:///:memory:",
        session_ttl_minutes=60,
        media_root=str(tmp_path / "media"),
    )


@pytest.fixture()
async def engine() -> AsyncIterator[AsyncEngine]:
    """Per-test SQLite engine with all tables created."""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture()
async def session_factory(
    engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    """Session factory bound to the test engine."""
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)

    # Seed the platform roles.
    async with factory() as session, session.begin():
        await AuthService(session).ensure_default_role_exists()
    return factory


@pytest.fixture(autouse=True)
def _media_root(monkeypatch: Any, settings: Settings) -> None:
    """Point MediaService at the test media root (tmp_path), not cached env settings."""
    monkeypatch.setattr("app.services.media_service.get_settings", lambda: settings)


@pytest.fixture()
async def app(settings: Settings, session_factory: async_sessionmaker[AsyncSession]) -> Any:
    """App instance with the database dependency overridden."""
    application = create_app(settings)

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session, session.begin():
            yield session

    application.dependency_overrides[get_db] = override_get_db
    return application


@pytest.fixture()
async def client(app: Any) -> AsyncIterator[AsyncClient]:
    """Async HTTP client against the test app."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture()
async def _platform_admin(session_factory: Any) -> None:
    """Seed a platform admin user directly through the service layer."""
    from app.services.auth_service import AuthService

    async with session_factory() as session, session.begin():
        await AuthService(session).create_user(
            email="admin@platform.io",
            password="admin-secret-1",
            full_name="Platform Admin",
            tenant_id=None,
            role_names=["super_admin"],
            is_platform_admin=True,
        )


@pytest.fixture()
async def tenant_admin(client: AsyncClient, _platform_admin: Any) -> dict[str, Any]:
    """Login as the demo tenant admin (created via platform admin bootstrap)."""
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@platform.io", "password": "admin-secret-1"},
    )
    assert resp.status_code == 200
    client.cookies.update(resp.cookies)
    # Create a tenant with its admin.
    resp = await client.post(
        "/api/v1/tenants",
        json={
            "name": "AI Co",
            "admin_email": "ai@aico.io",
            "admin_password": "aico-secret-1",
            "admin_full_name": "AI Co Admin",
        },
    )
    tenant = resp.json()
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "ai@aico.io", "password": "aico-secret-1"},
    )
    client.cookies.update(resp.cookies)
    return tenant
