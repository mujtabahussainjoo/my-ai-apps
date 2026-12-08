"""Unit tests for the SecretCipher, masking and provider registry."""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from app.ai.providers.base import LLMProvider
from app.ai.providers.registry import create_provider, provider_types
from app.core.security import SecretCipher, mask_secret


def _key() -> str:
    """A valid fernet key for tests."""
    return Fernet.generate_key().decode()


def test_cipher_roundtrip() -> None:
    key = _key()
    cipher = SecretCipher(key)
    token = cipher.encrypt("sk-very-secret")
    assert "very-secret" not in token
    assert cipher.decrypt(token) == "sk-very-secret"
    # Same key decrypts across instances.
    assert SecretCipher(key).decrypt(token) == "sk-very-secret"
    # A different key cannot decrypt.
    assert SecretCipher(_key()).decrypt(token) is None


def test_cipher_dev_fallback_is_deterministic() -> None:
    """Without ENCRYPTION_KEY (dev), both instances share the fallback key."""
    token = SecretCipher().encrypt("secret")
    assert SecretCipher().decrypt(token) == "secret"


def test_mask_secret() -> None:
    assert mask_secret("sk-abcdef1234567890") == "sk-…7890"
    assert mask_secret("short") == "…rt"


def test_registry_lists_all_types() -> None:
    types = provider_types()
    assert {"openai", "anthropic", "gemini", "ollama", "openai_compatible"} == set(types)


def test_registry_creates_adapters() -> None:
    for provider_type in provider_types():
        adapter = create_provider(provider_type, api_key="k", api_base_url="http://x")
        assert isinstance(adapter, LLMProvider)


def test_registry_rejects_unknown() -> None:
    with pytest.raises(ValueError, match="Unknown provider type"):
        create_provider("nope")


def test_openai_compatible_uses_base_url() -> None:
    adapter = create_provider("openai_compatible", api_base_url="http://gateway:9000/v1")
    assert adapter.name == "openai_compatible"
    assert str(adapter._client.base_url) == "http://gateway:9000/v1/"  # type: ignore[attr-defined]
