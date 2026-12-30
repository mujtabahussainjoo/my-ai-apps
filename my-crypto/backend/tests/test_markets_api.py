import pytest
from datetime import datetime, timezone
from decimal import Decimal

from app.db.models import Cryptocurrency, MarketSnapshot, TradingPair


@pytest.fixture
def two_pairs(db, clean_market_tables):
    btc = Cryptocurrency(
        coingecko_id="bitcoin", symbol="BTC", name="Bitcoin", market_cap_rank=1, is_eligible=True
    )
    xyz = Cryptocurrency(
        coingecko_id="xyzcoin", symbol="XYZ", name="Xyz Coin", market_cap_rank=50, is_eligible=True
    )
    db.add_all([btc, xyz])
    db.flush()
    p1 = TradingPair(
        exchange_id="binance", symbol="BTC/USDT", base_symbol="BTC", quote_symbol="USDT",
        cryptocurrency_id=btc.id, is_eligible=True,
    )
    p2 = TradingPair(
        exchange_id="binance", symbol="XYZ/USDT", base_symbol="XYZ", quote_symbol="USDT",
        cryptocurrency_id=xyz.id, is_eligible=True,
    )
    db.add_all([p1, p2])
    db.flush()
    now = datetime.now(timezone.utc)
    db.add(
        MarketSnapshot(
            trading_pair_id=p1.id, price=Decimal("95000"), change_pct_24h=Decimal("2.5"),
            volume_24h=Decimal("2000000000"), spread_bps=Decimal("1.5"),
            liquidity_score=Decimal("95"), snapshot_at=now,
            raw={"scan": {"score": 55.0, "trend": "uptrend", "reasons": ["breakout"], "analysis": {"rsi_14": 61.0, "adx_14": 28.0}}},
        )
    )
    db.add(
        MarketSnapshot(
            trading_pair_id=p2.id, price=Decimal("1.25"), change_pct_24h=Decimal("-1.0"),
            volume_24h=Decimal("300000"), spread_bps=Decimal("8.0"),
            liquidity_score=Decimal("35"), snapshot_at=now,
            raw={"scan": {"score": 30.0, "trend": "range", "reasons": [], "analysis": {}}},
        )
    )
    db.commit()
    return p1, p2


class TestListPairs:
    def test_requires_auth(self, client):
        resp = client.get("/api/v1/markets/pairs")
        assert resp.status_code == 401

    def test_returns_pairs_with_snapshots(self, client, auth_headers, two_pairs):
        p1, p2 = two_pairs
        resp = client.get("/api/v1/markets/pairs", headers=auth_headers)
        assert resp.status_code == 200
        rows = resp.json()
        assert len(rows) == 2
        by_symbol = {r["symbol"]: r for r in rows}
        assert by_symbol["BTC/USDT"]["price"] == "95000.0000000000"
        assert by_symbol["BTC/USDT"]["coin"]["name"] == "Bitcoin"
        assert by_symbol["BTC/USDT"]["scan"]["score"] == 55.0

    def test_search_filter(self, client, auth_headers, two_pairs):
        resp = client.get("/api/v1/markets/pairs", headers=auth_headers, params={"q": "bitco"})
        rows = resp.json()
        assert len(rows) == 1
        assert rows[0]["symbol"] == "BTC/USDT"

    def test_sort_by_volume(self, client, auth_headers, two_pairs):
        resp = client.get("/api/v1/markets/pairs", headers=auth_headers)
        rows = resp.json()
        assert rows[0]["symbol"] == "BTC/USDT"
        resp = client.get(
            "/api/v1/markets/pairs", headers=auth_headers, params={"sort": "volume", "order": "asc"}
        )
        rows = resp.json()
        assert rows[0]["symbol"] == "XYZ/USDT"


class TestPairDetailAndCandles:
    def test_pair_detail(self, client, auth_headers, two_pairs):
        p1, _ = two_pairs
        resp = client.get(f"/api/v1/markets/pairs/{p1.id}", headers=auth_headers)
        assert resp.status_code == 200
        body = resp.json()
        assert body["symbol"] == "BTC/USDT"
        assert body["latest_snapshot"]["price"] == "95000.0000000000"
        assert body["indicators_by_timeframe"] == {}

    def test_pair_detail_404(self, client, auth_headers, two_pairs):
        from uuid import uuid4

        resp = client.get(f"/api/v1/markets/pairs/{uuid4()}", headers=auth_headers)
        assert resp.status_code == 404

    def test_candles_endpoint(self, client, auth_headers, two_pairs, db):
        from app.services.market_data import upsert_candles

        p1, _ = two_pairs
        candles = [
            [1700000000000 + i * 3600000, 100 + i, 101 + i, 99 + i, 100.5 + i, 1000.0]
            for i in range(5)
        ]
        upsert_candles(db, str(p1.id), "1h", candles)
        db.commit()
        resp = client.get(
            f"/api/v1/markets/pairs/{p1.id}/candles",
            headers=auth_headers,
            params={"timeframe": "1h"},
        )
        assert resp.status_code == 200
        rows = resp.json()
        assert len(rows) == 5
        assert rows[0]["close"] == "100.5000000000"
        assert rows[-1]["close"] == "104.5000000000"


class TestScanLatest:
    def test_scan_latest_ordered_by_score(self, client, auth_headers, two_pairs):
        resp = client.get("/api/v1/markets/scan/latest", headers=auth_headers)
        assert resp.status_code == 200
        rows = resp.json()
        assert len(rows) == 2
        assert rows[0]["symbol"] == "BTC/USDT"
        assert rows[0]["scan_score"] >= rows[1]["scan_score"]
        assert rows[0]["trend"] == "uptrend"
        assert "breakout" in rows[0]["reasons"]


class TestSyncEndpoint:
    def test_sync_requires_auth(self, client):
        resp = client.post("/api/v1/markets/sync")
        assert resp.status_code == 401

    def test_sync_inline_fallback(self, clean_market_tables, client, auth_headers, db, monkeypatch):
        class FakeTask:
            def delay(self):
                raise RuntimeError("no broker")

        monkeypatch.setattr("app.workers.tasks.sync_universe_task", FakeTask())
        monkeypatch.setattr("app.workers.tasks.update_candles_task", FakeTask())
        monkeypatch.setattr("app.workers.tasks.scan_market_task", FakeTask())

        class FakeCG:
            def markets_page(self, page=1, per_page=250):
                return [
                    {
                        "id": "bitcoin", "symbol": "btc", "name": "Bitcoin",
                        "image": None, "market_cap_rank": 1, "market_cap": 1e12,
                        "total_volume": 2e10, "current_price": 95000,
                        "price_change_percentage_24h": 2.0, "categories": [],
                    }
                ] if page == 1 else []

        class FakeExchange:
            exchange_id = "binance"

            def spot_markets(self):
                return [
                    {"symbol": "BTC/USDT", "base": "BTC", "quote": "USDT",
                     "min_notional": 5.0, "tick_size": 0.01, "step_size": 0.00001}
                ]

        import app.services.market_data as md

        monkeypatch.setattr(md, "CoinGeckoClient", lambda: FakeCG())
        monkeypatch.setattr(md, "get_exchange", lambda: FakeExchange())
        monkeypatch.setattr(md, "update_candles", lambda db, pair_limit=None: {"pairs": 0, "timeframes_updated": 0, "errors": 0})

        import app.services.scanner as scanner_mod

        monkeypatch.setattr(scanner_mod, "scan_market", lambda db, timeframe="1h": [])

        resp = client.post(
            "/api/v1/markets/sync",
            headers=auth_headers,
            params={"include_candles": True, "include_scan": True},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["mode"] == "inline"
        assert body["summary"]["coins"] == 1
        assert body["summary"]["scan_count"] == 0
