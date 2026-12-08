"""Security primitives: password hashing, session tokens, CSRF tokens."""

from __future__ import annotations

import hmac
import secrets
import uuid
from typing import Any

import bcrypt
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

_BCRYPT_ROUNDS = 12
_TOKEN_BYTES = 32


class SecretCipher:
    """Fernet encrypt/decrypt for provider + integration credentials.

    Decrypt is available to service code only — never serialized to API
    responses, logs or clients.
    """

    # Development-only deterministic fallback so dev restarts/tests keep
    # decrypting previously stored secrets. Never used in production.
    _DEV_FALLBACK_KEY = "j11mk-miCqRF8sv5JdUv9S7eEvznNlJLPprNoy0xmnQ="

    def __init__(self, key: str | None = None) -> None:
        settings = get_settings()
        key_material = key or settings.encryption_key.get_secret_value()
        if not key_material:
            if settings.is_production:
                raise RuntimeError(
                    "ENCRYPTION_KEY must be set in production. Generate with: "
                    'python -c "from cryptography.fernet import Fernet; '
                    'print(Fernet.generate_key().decode())"'
                )
            key_material = self._DEV_FALLBACK_KEY
        self._fernet = Fernet(key_material.encode())

    def encrypt(self, plaintext: str) -> str:
        """Encrypt a secret for storage."""
        return self._fernet.encrypt(plaintext.encode()).decode()

    def decrypt(self, ciphertext: str) -> str | None:
        """Decrypt a stored secret; None when the key does not match."""
        try:
            return self._fernet.decrypt(ciphertext.encode()).decode()
        except InvalidToken:
            return None


def mask_secret(plaintext: str) -> str:
    """Masked preview for API responses (e.g. ``sk-…wxyz``)."""
    if len(plaintext) <= 8:
        return "…" + plaintext[-2:]
    return plaintext[:3] + "…" + plaintext[-4:]


def hash_password(password: str) -> str:
    """Hash a password with bcrypt (cost 12)."""
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters.")
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=_BCRYPT_ROUNDS)).decode()


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a password against its bcrypt hash."""
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


def generate_session_token() -> str:
    """Opaque high-entropy session token (stored hashed server-side)."""
    return secrets.token_urlsafe(_TOKEN_BYTES)


def hash_session_token(token: str) -> str:
    """SHA-256 hex of the token — the value persisted in the session table."""
    import hashlib

    return hashlib.sha256(token.encode()).hexdigest()


def generate_csrf_token() -> str:
    """Double-submit CSRF token."""
    return secrets.token_urlsafe(24)


def csrf_matches(cookie_token: str | None, header_token: str | None) -> bool:
    """Constant-time comparison of the double-submit CSRF pair."""
    if not cookie_token or not header_token:
        return False
    return hmac.compare_digest(cookie_token, header_token)


def new_correlation_id() -> str:
    """Hex correlation id (32 chars)."""
    return uuid.uuid4().hex


def jwt_encode(claims: dict[str, Any], ttl_seconds: int) -> str:
    """Encode a short-lived service token (HS256). Reserved for machine clients."""
    import time

    import jwt

    settings = get_settings()
    payload = {
        **claims,
        "exp": int(time.time()) + ttl_seconds,
        "iss": "shoppilot",
    }
    return jwt.encode(payload, settings.jwt_secret_key.get_secret_value(), "HS256")


def jwt_decode(token: str) -> dict[str, Any]:
    """Decode + validate a service token; raises on invalid/expired."""
    import jwt

    settings = get_settings()
    decoded: dict[str, Any] = jwt.decode(
        token, settings.jwt_secret_key.get_secret_value(), algorithms=["HS256"], issuer="shoppilot"
    )
    return decoded
