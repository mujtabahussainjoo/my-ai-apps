import pytest


class TestFxRate:
    def test_requires_auth(self, client):
        resp = client.get("/api/v1/markets/fx-rate")
        assert resp.status_code == 401

    def test_returns_rate(self, client, auth_headers, monkeypatch):
        from app.services import fx

        monkeypatch.setattr(
            fx, "get_usd_inr_rate",
            lambda: {
                "base": "USD", "quote": "INR", "rate": 92.5,
                "source": "coingecko", "fetched_at": "2026-01-01T00:00:00+00:00",
            },
        )
        resp = client.get("/api/v1/markets/fx-rate", headers=auth_headers)
        assert resp.status_code == 200
        body = resp.json()
        assert body["base"] == "USD"
        assert body["quote"] == "INR"
        assert body["rate"] == 92.5
        assert body["source"] == "coingecko"

    def test_service_fallback(self, monkeypatch):
        from app.services import fx

        def _boom(cg):
            raise RuntimeError("cg down")

        monkeypatch.setattr(fx, "_rate_from_coingecko", _boom)
        monkeypatch.setattr(fx, "_rate_from_erapi", lambda: 91.2)
        result = fx.get_usd_inr_rate()
        assert result["rate"] == 91.2
        assert result["source"] == "open.er-api.com"
