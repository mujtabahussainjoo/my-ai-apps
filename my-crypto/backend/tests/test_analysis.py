import httpx
import pytest
from datetime import datetime, timedelta, timezone
from sqlalchemy import select

from app.db.models import Cryptocurrency, FundamentalMetric, TechnicalIndicator, TradingPair
from app.services import analysis as an


@pytest.fixture
def seeded_coin_pair(db, clean_market_tables):
    coin = Cryptocurrency(
        coingecko_id="testcoin", symbol="TEST", name="Test Protocol", market_cap_rank=10, is_eligible=True
    )
    db.add(coin)
    db.flush()
    pair = TradingPair(
        exchange_id="binance",
        symbol="TEST/USDT",
        base_symbol="TEST",
        quote_symbol="USDT",
        cryptocurrency_id=coin.id,
        is_eligible=True,
    )
    db.add(pair)
    db.flush()
    return coin, pair


def seed_candles(db, pair, n=320):
    import numpy as np
    import pandas as pd
    from app.services.market_data import upsert_candles

    rng = np.random.default_rng(3)
    closes = np.linspace(100, 130, n) + rng.normal(0, 0.5, n)
    base_time = datetime(2026, 11, 1, tzinfo=timezone.utc)
    rows = []
    for i in range(n):
        close = float(closes[i])
        open_ = float(closes[i - 1]) if i > 0 else close
        rows.append(
            [
                int((base_time + timedelta(hours=i)).timestamp() * 1000),
                open_,
                max(open_, close) + 0.5,
                min(open_, close) - 0.5,
                close,
                1500.0 + rng.uniform(0, 300),
            ]
        )
    upsert_candles(db, str(pair.id), "1h", rows)


class TestPersistTechnicalIndicators:
    def test_creates_row_with_analysis(self, db, seeded_coin_pair):
        _, pair = seeded_coin_pair
        seed_candles(db, pair)
        result = an.persist_technical_indicators(db, pair, "1h")
        db.commit()
        assert result is not None
        assert result["trend"] in ("uptrend", "range")
        row = db.execute(select(TechnicalIndicator)).scalars().one()
        assert row.rsi_14 is not None
        assert row.analysis["trend"] == result["trend"]

    def test_idempotent_upsert_same_candle(self, db, seeded_coin_pair):
        _, pair = seeded_coin_pair
        seed_candles(db, pair)
        an.persist_technical_indicators(db, pair, "1h")
        db.commit()
        an.persist_technical_indicators(db, pair, "1h")
        db.commit()
        rows = db.execute(select(TechnicalIndicator)).scalars().all()
        assert len(rows) == 1

    def test_compute_all_indicators_multiple_timeframes(self, db, seeded_coin_pair):
        _, pair = seeded_coin_pair
        seed_candles(db, pair)
        import numpy as np
        import pandas as pd
        from app.services.market_data import upsert_candles

        rng = np.random.default_rng(4)
        closes = np.linspace(100, 110, 120)
        base_time = datetime(2026, 12, 1, tzinfo=timezone.utc)
        rows = [
            [
                int((base_time + timedelta(minutes=15 * i)).timestamp() * 1000),
                float(closes[max(0, i - 1)]),
                float(closes[i]) + 0.5,
                float(closes[i]) - 0.5,
                float(closes[i]),
                1000.0,
            ]
            for i in range(120)
        ]
        upsert_candles(db, str(pair.id), "15m", rows)

        result = an.compute_all_indicators(db)
        assert result["timeframe_rows"] >= 2

    def test_insufficient_data_skips(self, db, seeded_coin_pair):
        _, pair = seeded_coin_pair
        assert an.persist_technical_indicators(db, pair, "1h") is None


class TestFundamentalEvidence:
    def _mock_detail(self):
        return {
            "categories": ["Smart Contract Platform"],
            "links": {"homepage": ["https://test.example"]},
            "developer_data": {"commit_count_4_weeks": 42, "stars": 1234, "forks": 100},
            "community_data": {"sentiment_votes_up_percentage": 65.5},
            "market_data": {
                "market_cap": {"usd": 1_000_000_000.0},
                "fully_diluted_valuation": {"usd": 2_000_000_000.0},
                "circulating_supply": 500_000_000.0,
                "total_supply": 1_000_000_000.0,
                "max_supply": 1_000_000_000.0,
            },
        }

    def test_fetch_and_derive(self, db, seeded_coin_pair, monkeypatch):
        coin, pair = seeded_coin_pair
        calls = {"count": 0}

        class FakeCG:
            def coin_detail(self, coin_id):
                calls["count"] += 1
                return self._mock_detail()

        FakeCG._mock_detail = self._mock_detail
        monkeypatch.setattr(an, "CoinGeckoClient", lambda: FakeCG())

        class FakeLlama:
            def protocol_tvl(self, name, symbol):
                return {
                    "slug": "test-protocol",
                    "name": name,
                    "tvl": 250_000_000.0,
                    "chain": "Ethereum",
                    "change_1d": 1.2,
                    "change_7d": -2.0,
                    "category": "Layer 1",
                    "source": "defillama",
                }

        monkeypatch.setattr(an, "DefiLlamaClient", lambda: FakeLlama())

        pack = an.fundamental_evidence(db, coin)
        db.commit()
        assert pack["status"] == "ok"
        assert pack["market_cap"] == 1_000_000_000.0
        assert pack["supply_gap_pct"] == pytest.approx(100.0)
        assert pack["unlock_pressure"] == "high"
        assert pack["fdv_to_mcap"] == pytest.approx(2.0)
        assert pack["tvl_to_mcap"] == pytest.approx(0.25)
        assert pack["github_commits_30d"] == 42
        sources = [s["provider"] for s in pack["sources"]]
        assert "coingecko" in sources and "defillama" in sources

        assert calls["count"] == 1
        pack2 = an.fundamental_evidence(db, coin)
        assert calls["count"] == 1
        assert pack2["status"] == "ok"

    def test_force_refresh(self, db, seeded_coin_pair, monkeypatch):
        coin, _ = seeded_coin_pair

        class FakeCG:
            def coin_detail(self, coin_id):
                return self._mock_detail()

        FakeCG._mock_detail = self._mock_detail
        monkeypatch.setattr(an, "CoinGeckoClient", lambda: FakeCG())
        monkeypatch.setattr(an, "DefiLlamaClient", lambda: None)
        an.fundamental_evidence(db, coin)
        db.commit()
        an.fundamental_evidence(db, coin, force_refresh=True)
        metrics = db.execute(select(FundamentalMetric)).scalars().all()
        assert len(metrics) == 2

    def test_no_data_status(self, db, seeded_coin_pair):
        coin, _ = seeded_coin_pair
        pack = an.fundamental_evidence(db, coin)
        assert pack["status"] == "no_data"
