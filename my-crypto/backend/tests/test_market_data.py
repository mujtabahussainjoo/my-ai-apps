from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.db.models import Cryptocurrency, MarketCandle, TradingPair
from app.services import market_data as md


class TestClassifyAsset:
    def test_stablecoin_symbol(self):
        assert md.classify_asset("USDT", "Tether", [], 3) == "stablecoin"

    def test_stablecoin_category(self):
        assert md.classify_asset("XYZ", "Whatever", ["Stablecoins"], 50) == "stablecoin"

    def test_wrapped(self):
        assert md.classify_asset("WBTC", "Wrapped Bitcoin", [], 15) == "wrapped_or_staked"

    def test_leveraged_token(self):
        assert md.classify_asset("BTC3L", "Bitcoin 3x Leveraged", [], 80) == "leveraged_token"

    def test_normal_asset_passes(self):
        assert md.classify_asset("BTC", "Bitcoin", [], 1) is None
        assert md.classify_asset("SOL", "Solana", ["Smart Contract Platform"], 5) is None


class TestLiquidityScore:
    def test_zero_for_no_volume(self):
        assert md.liquidity_score(None) == 0
        assert md.liquidity_score(0) == 0

    def test_low_volume_small(self):
        assert md.liquidity_score(1e5) < 30

    def test_benchmark_volume(self):
        assert md.liquidity_score(1e9) == 100.0

    def test_monotonic(self):
        scores = [md.liquidity_score(v) for v in (1e6, 1e7, 1e8, 5e8)]
        assert scores == sorted(scores)


class TestUpsertCandles:
    def test_insert_and_update(self, db, clean_market_tables):
        pair = TradingPair(
            exchange_id="binance", symbol="TEST/USDT", base_symbol="TEST", quote_symbol="USDT"
        )
        db.add(pair)
        db.flush()
        base = int(datetime(2026, 12, 20, tzinfo=UTC).timestamp() * 1000)
        hour = 3600_000
        candles = [[base + i * hour, 100 + i, 101 + i, 99 + i, 100.5 + i, 1000 + i] for i in range(5)]
        assert md.upsert_candles(db, str(pair.id), "1h", candles) == 5

        updated = [[base, 100, 101, 99, 111.11, 1000]]
        md.upsert_candles(db, str(pair.id), "1h", updated)
        rows = db.execute(
            select(MarketCandle).where(MarketCandle.trading_pair_id == pair.id).order_by(MarketCandle.open_time)
        ).scalars().all()
        assert len(rows) == 5
        assert float(rows[0].close) == 111.11
        assert rows[0].closed is True

    def test_forming_candle_not_closed(self, db, clean_market_tables):
        pair = TradingPair(
            exchange_id="binance", symbol="TEST2/USDT", base_symbol="TEST2", quote_symbol="USDT"
        )
        db.add(pair)
        db.flush()
        now_ms = int((datetime.now(UTC) - timedelta(minutes=10)).timestamp() * 1000)
        md.upsert_candles(db, str(pair.id), "1h", [[now_ms, 1, 2, 0.5, 1.5, 10]])
        row = db.execute(select(MarketCandle)).scalars().first()
        assert row.closed is False


class TestBackfillCandles:
    def test_backfill_pages_and_upserts(self, db, clean_market_tables, monkeypatch):
        pair = TradingPair(
            exchange_id="binance", symbol="BFILL/USDT", base_symbol="BFILL", quote_symbol="USDT", is_eligible=True
        )
        db.add(pair)
        db.commit()

        hour = 3_600_000
        start_ms = int(datetime(2026, 11, 1, tzinfo=UTC).timestamp() * 1000)
        total = 1500  # forces at least 2 pages with batch_size=1000
        all_candles = [[start_ms + i * hour, 100, 101, 99, 100.5, 10] for i in range(total)]
        calls = []

        class FakeExchange:
            def fetch_ohlcv(self, symbol, timeframe, limit, since=None):
                calls.append((symbol, timeframe, limit, since))
                return [c for c in all_candles if c[0] >= since][:limit]

        monkeypatch.setattr(md, "get_exchange", lambda: FakeExchange())
        summary = md.backfill_candles(db, timeframe="1h", days=90, pair_limit=1, batch_size=1000)
        assert summary["pairs"] == 1
        assert summary["candles"] == total
        assert summary["errors"] == 0
        assert len(calls) >= 2
        assert calls[0][2] == 1000  # batch size honored
        rows = db.execute(
            select(MarketCandle).where(MarketCandle.trading_pair_id == pair.id).order_by(MarketCandle.open_time)
        ).scalars().all()
        assert len(rows) == total
        assert rows[0].open_time == datetime(2026, 11, 1)

        # Re-run is idempotent (no duplicates).
        summary2 = md.backfill_candles(db, timeframe="1h", days=90, pair_limit=1, batch_size=1000)
        assert summary2["candles"] == total
        rows2 = db.execute(select(MarketCandle).where(MarketCandle.trading_pair_id == pair.id)).scalars().all()
        assert len(rows2) == total

    def test_backfill_rejects_unknown_timeframe(self, db):
        with pytest.raises(ValueError):
            md.backfill_candles(db, timeframe="7h", days=1)


def _fake_coin(id, symbol, name, rank, categories=None):
    return {
        "id": id,
        "symbol": symbol,
        "name": name,
        "image": f"https://img/{id}.png",
        "market_cap_rank": rank,
        "market_cap": 1e10,
        "total_volume": 5e8,
        "current_price": 100,
        "price_change_percentage_24h": 2.5,
        "categories": categories or [],
    }


class TestSyncUniverse:
    def test_sync_universe_creates_coins_and_pairs(self, db, clean_market_tables, monkeypatch):
        fake_coins = [
            _fake_coin("bitcoin", "btc", "Bitcoin", 1),
            _fake_coin("ethereum", "eth", "Ethereum", 2),
            _fake_coin("tether", "usdt", "Tether", 3, ["Cryptocurrency"]),
            _fake_coin("wrapped-bitcoin", "wbtc", "Wrapped Bitcoin", 4),
            _fake_coin("lev-btc", "btc3l", "Bitcoin 3x Leveraged", 5),
        ]

        class FakeCG:
            def markets_page(self, page=1, per_page=250):
                return fake_coins if page == 1 else []

        fake_markets = [
            {"symbol": "BTC/USDT", "base": "BTC", "quote": "USDT", "min_notional": 5.0, "tick_size": 0.01, "step_size": 0.00001},
            {"symbol": "ETH/USDT", "base": "ETH", "quote": "USDT", "min_notional": 5.0, "tick_size": 0.01, "step_size": 0.001},
            {"symbol": "WBTC/USDT", "base": "WBTC", "quote": "USDT", "min_notional": 5.0, "tick_size": 0.01, "step_size": 0.0001},
            {"symbol": "FAKE/USDT", "base": "FAKE", "quote": "USDT", "min_notional": 5.0, "tick_size": 0.01, "step_size": 1.0},
        ]

        class FakeExchange:
            exchange_id = "binance"

            def spot_markets(self):
                return fake_markets

        monkeypatch.setattr(md, "CoinGeckoClient", lambda: FakeCG())
        monkeypatch.setattr(md, "get_exchange", lambda: FakeExchange())

        summary = md.sync_universe(db, top_n=5)
        assert summary["coins"] == 5
        assert summary["excluded"] == 3

        btc = db.scalar(select(Cryptocurrency).where(Cryptocurrency.coingecko_id == "bitcoin"))
        assert btc is not None and btc.is_eligible
        tether = db.scalar(select(Cryptocurrency).where(Cryptocurrency.coingecko_id == "tether"))
        assert not tether.is_eligible and tether.excluded_reason == "stablecoin"

        btc_pair = db.scalar(select(TradingPair).where(TradingPair.symbol == "BTC/USDT"))
        assert btc_pair.is_eligible is True
        assert btc_pair.cryptocurrency_id == btc.id
        assert float(btc_pair.min_notional) == 5.0

        wbtc_pair = db.scalar(select(TradingPair).where(TradingPair.symbol == "WBTC/USDT"))
        assert wbtc_pair.is_eligible is False
        fake_pair = db.scalar(select(TradingPair).where(TradingPair.symbol == "FAKE/USDT"))
        assert fake_pair.is_eligible is False and fake_pair.cryptocurrency_id is None

    def test_sync_universe_idempotent(self, db, clean_market_tables, monkeypatch):
        fake_coins = [_fake_coin("bitcoin", "btc", "Bitcoin", 1)]

        class FakeCG:
            def markets_page(self, page=1, per_page=250):
                return fake_coins if page == 1 else []

        class FakeExchange:
            exchange_id = "binance"

            def spot_markets(self):
                return [{"symbol": "BTC/USDT", "base": "BTC", "quote": "USDT", "min_notional": None, "tick_size": None, "step_size": None}]

        monkeypatch.setattr(md, "CoinGeckoClient", lambda: FakeCG())
        monkeypatch.setattr(md, "get_exchange", lambda: FakeExchange())

        md.sync_universe(db, top_n=1)
        md.sync_universe(db, top_n=1)
        coins = db.execute(select(Cryptocurrency)).scalars().all()
        pairs = db.execute(select(TradingPair)).scalars().all()
        assert len(coins) == 1
        assert len(pairs) == 1
