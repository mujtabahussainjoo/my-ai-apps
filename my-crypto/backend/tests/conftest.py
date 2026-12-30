import os

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+psycopg://crypto:crypto_dev_password@localhost:5433/crypto_test",
)
os.environ.setdefault("REDIS_URL", "redis://localhost:6380/0")
os.environ.setdefault("SECRET_KEY", "test-secret-key-0123456789abcdef0123456789abcdef")
os.environ.setdefault("ENCRYPTION_KEY", "test-encryption-key")
os.environ.setdefault("APP_ENV", "test")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db.base import Base
from app.db.session import engine, SessionLocal
from app.main import app


@pytest.fixture(scope="session", autouse=True)
def setup_database():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
        session.rollback()
    finally:
        session.close()


@pytest.fixture
def clean_market_tables(db):
    from sqlalchemy import text

    db.execute(
        text(
            "TRUNCATE market_candles, market_snapshots, technical_indicators, "
            "fundamental_metrics, agent_analysis, trade_recommendations, "
            "demo_orders, demo_positions, demo_trades, live_orders, live_trades, "
            "portfolio_snapshots, trading_pairs, "
            "cryptocurrencies, agent_runs, audit_logs, accounts RESTART IDENTITY CASCADE"
        )
    )
    db.commit()
    yield


@pytest.fixture
def current_user(client, db):
    """Register a user via the API and return the DB row (the token's identity)."""
    from app.db.models import User as UserModel

    email = f"user-{os.urandom(4).hex()}@example.com"
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "SuperSecret123", "display_name": "Tester"},
    )
    assert resp.status_code == 201, resp.text
    return db.query(UserModel).filter(UserModel.email == email).one()


@pytest.fixture
def auth_headers(current_user):
    from app.core.security import create_access_token

    return {"Authorization": f"Bearer {create_access_token(str(current_user.id))}"}


@pytest.fixture
def reset_redis():
    from app.core.deps import get_redis

    get_redis().flushdb()
    yield
    get_redis().flushdb()
