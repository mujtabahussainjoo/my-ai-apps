"""Seed development data: platform roles, a demo tenant, admin and stores.

Run inside Docker:  docker compose exec backend python -m scripts.seed_dev_data
Only meaningful in development; refuses to run in production unless
ALLOW_SEED_IN_PROD=1 is set. Idempotent — safe to run repeatedly.
"""

from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import Sequence

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.security import hash_password
from database.models import Role, Store, Tenant, User

DEMO_TENANT_SLUG = "demo-tenant"
DEMO_TENANT_NAME = "Demo Tenant"
DEMO_ADMIN_EMAIL = "admin@demo.io"
DEMO_ADMIN_PASSWORD = "demo-admin-password"
DEMO_STORES: Sequence[tuple[str, str, str]] = (
    ("Main Magento Store", "https://magento.demo.local", "magento"),
    ("Second Storefront", "https://shop2.demo.local", "magento"),
)


async def _get_or_create_role(session: AsyncSession, name: str) -> Role:
    """Fetch or create a role by name."""
    role = (await session.execute(select(Role).where(Role.name == name))).scalar_one_or_none()
    if role is None:
        role = Role(name=name)
        session.add(role)
    return role


async def seed() -> None:
    """Idempotently create demo roles + tenant + admin + stores."""
    settings = get_settings()
    if settings.is_production and not os.environ.get("ALLOW_SEED_IN_PROD"):
        print("Refusing to seed in production. Set ALLOW_SEED_IN_PROD=1 to override.")
        return

    engine = create_async_engine(settings.database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session, session.begin():
            for role_name in (
                "super_admin",
                "tenant_admin",
                "developer",
                "support_agent",
                "analyst",
                "read_only",
            ):
                await _get_or_create_role(session, role_name)

            tenant = (
                await session.execute(select(Tenant).where(Tenant.slug == DEMO_TENANT_SLUG))
            ).scalar_one_or_none()
            if tenant is None:
                tenant = Tenant(name=DEMO_TENANT_NAME, slug=DEMO_TENANT_SLUG)
                session.add(tenant)
                await session.flush()
                print(f"[seed] created tenant {tenant.slug}")

            admin = (
                await session.execute(select(User).where(User.email == DEMO_ADMIN_EMAIL))
            ).scalar_one_or_none()
            if admin is None:
                tenant_admin = await _get_or_create_role(session, "tenant_admin")
                admin = User(
                    email=DEMO_ADMIN_EMAIL,
                    full_name="Demo Tenant Admin",
                    password_hash=hash_password(DEMO_ADMIN_PASSWORD),
                    tenant_id=tenant.id,
                    roles=[tenant_admin],
                )
                session.add(admin)
                print("[seed] created demo admin", DEMO_ADMIN_EMAIL)
            else:
                print("[seed] demo admin already exists")

            store_count = (
                (await session.execute(select(Store).where(Store.tenant_id == tenant.id)))
                .scalars()
                .all()
            )
            if not store_count:
                for name, url, platform in DEMO_STORES:
                    session.add(
                        Store(
                            tenant_id=tenant.id,
                            name=name,
                            base_url=url,
                            platform=platform,
                            is_default=name == DEMO_STORES[0][0],
                        )
                    )
                print(f"[seed] created {len(DEMO_STORES)} demo stores")
            else:
                print("[seed] demo stores already exist")

        print("[seed] done")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed())
