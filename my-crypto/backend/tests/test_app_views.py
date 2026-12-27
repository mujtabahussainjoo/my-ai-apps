from decimal import Decimal

from app.db.models import TradeRecommendation


class TestAppViews:
    def test_meta(self, client, auth_headers):
        resp = client.get("/api/v1/meta", headers=auth_headers)
        assert resp.status_code == 200
        body = resp.json()
        assert "live_trading_enabled" in body
        assert "timeframes" in body

    def test_risk_settings_get_and_update(self, client, auth_headers):
        resp = client.get("/api/v1/risk/settings", headers=auth_headers)
        assert resp.status_code == 200
        original = resp.json()
        assert Decimal(original["risk_per_trade_pct"]) == Decimal("0.5")

        resp = client.put(
            "/api/v1/risk/settings",
            headers=auth_headers,
            json={"risk_per_trade_pct": "0.75", "max_open_risk_pct": "2.5"},
        )
        assert resp.status_code == 200
        assert Decimal(resp.json()["risk_per_trade_pct"]) == Decimal("0.75")

        resp = client.put(
            "/api/v1/risk/settings",
            headers=auth_headers,
            json={"risk_per_trade_pct": "50"},
        )
        assert resp.status_code == 400

    def test_risk_settings_reject_bad_rr(self, client, auth_headers):
        resp = client.put(
            "/api/v1/risk/settings",
            headers=auth_headers,
            json={"min_risk_reward_ratio": "0.5"},
        )
        assert resp.status_code == 400

    def test_recommendations_list_and_detail(self, client, auth_headers, db, clean_market_tables):
        from datetime import datetime, timezone

        from app.db.models import AgentRun, Cryptocurrency, TradingPair

        coin = Cryptocurrency(coingecko_id="rec-coin", symbol="REC", name="Rec Coin", market_cap_rank=4, is_eligible=True)
        db.add(coin)
        db.flush()
        pair = TradingPair(exchange_id="binance", symbol="REC/USDT", base_symbol="REC", quote_symbol="USDT",
                           cryptocurrency_id=coin.id, is_eligible=True)
        db.add(pair)
        db.flush()
        run = AgentRun(run_type="analysis", trigger="manual")
        db.add(run)
        db.flush()
        rec = TradeRecommendation(
            run_id=run.id,
            cryptocurrency_id=coin.id,
            trading_pair_id=pair.id,
            crypto_name="Rec Coin",
            pair_symbol="REC/USDT",
            action="BUY",
            status="active",
            current_price=Decimal("10"),
            entry_price=Decimal("10"),
            stop_loss=Decimal("9.5"),
            target_1=Decimal("11"),
            risk_reward_ratio=Decimal("2"),
            confidence=Decimal("75"),
            timeframe="4h",
            technical_explanation="test explanation",
            expires_at=datetime.now(timezone.utc),
        )
        db.add(rec)
        db.commit()

        resp = client.get("/api/v1/recommendations", headers=auth_headers)
        assert resp.status_code == 200
        rows = resp.json()
        assert len(rows) == 1
        assert rows[0]["pair_symbol"] == "REC/USDT"
        assert rows[0]["action"] == "BUY"

        resp = client.get(f"/api/v1/recommendations/{rows[0]['id']}", headers=auth_headers)
        assert resp.status_code == 200

        resp = client.get("/api/v1/recommendations?status=executed", headers=auth_headers)
        assert resp.status_code == 200
        assert resp.json() == []

    def test_agent_runs_list(self, client, auth_headers, db, clean_market_tables):
        from app.db.models import AgentRun

        db.add(AgentRun(run_type="analysis", trigger="schedule"))
        db.add(AgentRun(run_type="scan", trigger="manual"))
        db.commit()
        resp = client.get("/api/v1/agents/runs", headers=auth_headers)
        assert resp.status_code == 200
        rows = resp.json()
        assert len(rows) >= 2
        assert rows[0]["status"] == "running"

        resp = client.get(f"/api/v1/agents/runs/{rows[0]['id']}", headers=auth_headers)
        assert resp.status_code == 200
        assert "analyses" in resp.json()
