import uuid

from sqlalchemy import select

from app.db.models import Account


def test_register_returns_tokens_and_user(client, db):
    email = f"reg-{uuid.uuid4().hex[:8]}@example.com"
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "SuperSecret123", "display_name": "Reg Tester"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["access_token"]
    assert body["refresh_token"]
    assert body["user"]["email"] == email

    accounts = db.execute(select(Account)).scalars().all()
    types = {a.account_type for a in accounts if a.user.email == email}
    assert types == {"demo", "live"}


def test_register_duplicate_email_conflict(client):
    email = f"dup-{uuid.uuid4().hex[:8]}@example.com"
    payload = {"email": email, "password": "SuperSecret123"}
    resp = client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 201
    resp = client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 409


def test_register_rejects_weak_password(client):
    resp = client.post(
        "/api/v1/auth/register", json={"email": f"w{uuid.uuid4().hex[:6]}@example.com", "password": "short"}
    )
    assert resp.status_code == 422


def test_login_success_and_failure(client):
    email = f"login-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/api/v1/auth/register", json={"email": email, "password": "SuperSecret123"})
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": "SuperSecret123"})
    assert resp.status_code == 200
    assert resp.json()["access_token"]
    bad = client.post("/api/v1/auth/login", json={"email": email, "password": "WrongPass123"})
    assert bad.status_code == 401


def test_me_requires_auth(client):
    resp = client.get("/api/v1/auth/me")
    assert resp.status_code == 401


def test_me_with_token(auth_headers, client):
    resp = client.get("/api/v1/auth/me", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json()["email"].endswith("@example.com")


def test_refresh_flow(client):
    email = f"ref-{uuid.uuid4().hex[:8]}@example.com"
    reg = client.post("/api/v1/auth/register", json={"email": email, "password": "SuperSecret123"})
    refresh_token = reg.json()["refresh_token"]
    resp = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert resp.status_code == 200
    new_tokens = resp.json()
    assert new_tokens["access_token"] != reg.json()["access_token"]
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {new_tokens['access_token']}"})
    assert me.status_code == 200


def test_refresh_rejects_access_token(client):
    email = f"bad-{uuid.uuid4().hex[:8]}@example.com"
    reg = client.post("/api/v1/auth/register", json={"email": email, "password": "SuperSecret123"})
    access = reg.json()["access_token"]
    resp = client.post("/api/v1/auth/refresh", json={"refresh_token": access})
    assert resp.status_code == 401


def test_tampered_token_rejected(client):
    resp = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not.a.jwt"})
    assert resp.status_code == 401
