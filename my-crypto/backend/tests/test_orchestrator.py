import pytest
from decimal import Decimal
from datetime import datetime, timezone

from sqlalchemy import select

from app.db.models import (
    Account,
    AgentAnalysis,
    AgentRun,
    Cryptocurrency,
    MarketSnapshot,
    TradeRecommendation,
    TradingPair,
    User,
)
from app.core.security import hash_password
from app.agents import orchestrator
from app.services import scanner as scanner_mod


def seed_uptrend(db, symbol="SCEN/USDT", volume=50_000_000, spike=True):
    import numpy as np
    import pandas as pd

    coin = Cryptocurrency(
        coingecko_id=f"id-{symbol}", symbol=symbol.split("/")[0], name="Scenario Coin",
        market_cap_rank=5, is_eligible=True,
    )
    db.add(coin)
    db.flush()
    pair = TradingPair(
        exchange_id="binance", symbol=symbol, base_symbol=symbol.split("/")[0],
        quote_symbol="USDT", cryptocurrency_id=coin.id, is_eligible=True,
    )
    db.add(pair)
    db.flush()
    rng = np.random.default_rng(11)
    n = 320
    closes = np.linspace(100, 145, n) + rng.normal(0, 0.4, n)
    base_time = datetime(2026, 11, 1, tzinfo=timezone.utc)
    rows = []
    for i in range(n):
        close = float(closes[i])
        open_ = float(closes[i - 1]) if i > 0 else close
        vol = 1000.0 + rng.uniform(0, 200)
        if spike and i == n - 1:
            vol = 5000.0
        rows.append([
            int((base_time + pd.Timedelta(hours=i)).timestamp() * 1000),
            open_, max(open_, close) + 0.4, min(open_, close) - 0.4, close, vol,
        ])
    from app.services.market_data import upsert_candles

    for tf in ("4h",):
        upsert_candles(db, str(pair.id), tf, rows)
    db.add(
        MarketSnapshot(
            trading_pair_id=pair.id, price=Decimal("145"), change_pct_24h=Decimal("3"),
            volume_24h=Decimal(str(volume)), spread_bps=Decimal("2"), liquidity_score=Decimal("85"),
            snapshot_at=datetime.now(timezone.utc),
        )
    )
    db.commit()
    return pair


@pytest.fixture
def demo_account(db, clean_market_tables):
    user = User(email=f"orch-{__import__('uuid').uuid4().hex[:8]}@example.com", password_hash=hash_password("SuperSecret123"))
    db.add(user)
    db.flush()
    account = Account(
        user_id=user.id, account_type="demo", base_currency="USDT",
        initial_balance=Decimal("10000"), current_balance=Decimal("10000"),
    )
    db.add(account)
    db.flush()
    return account


@pytest.fixture
def no_network_sentiment(monkeypatch):
    from app.agents import sentiment as sentiment_mod

    fake_evidence = lambda name, symbol: {
        "status": "ok", "coin": symbol, "coin_name": name,
        "fear_and_greed": {"value": 42, "classification": "Fear", "source": "alternative.me"},
        "trending": [], "news": {"coin": symbol, "total": 0, "positive_count": 0, "negative_count": 0},
        "sources": [{"provider": "test"}],
    }
    monkeypatch.setattr(sentiment_mod, "sentiment_evidence", fake_evidence)
    monkeypatch.setattr(orchestrator, "sentiment_evidence", fake_evidence)


@pytest.fixture
def no_network_fundamentals(monkeypatch):
    fake_pack = lambda db, coin, force_refresh=False: {
        "status": "no_data", "coin": coin.symbol, "sources": [],
    }
    monkeypatch.setattr(orchestrator, "fundamental_evidence", fake_pack)


class TestOrchestrator:
    def test_full_run_produces_persisted_recommendation(self, db, clean_market_tables, demo_account, no_network_sentiment, no_network_fundamentals):
        pair = seed_uptrend(db)
        summary = orchestrator.run_full_analysis(db, timeframe="4h", candidate_limit=3)
        assert summary["run_id"]
        decisions = summary["decisions"]
        assert len(decisions) == 1
        record = decisions[0]
        assert record["pair"] == "SCEN/USDT"
        assert record["action"] in ("STRONG_BUY", "BUY", "WAIT")
        assert record["scores"]["technical"] > 60

        rec_rows = db.execute(select(TradeRecommendation)).scalars().all()
        assert len(rec_rows) >= 1
        rec = rec_rows[0]
        assert rec.action.value in ("STRONG_BUY", "BUY", "WAIT")
        assert rec.confidence >= Decimal("50")
        assert rec.technical_explanation
        assert rec.data_sources
        assert rec.invalidation_conditions
        if rec.action.value in ("strong_buy", "buy"):
            assert rec.stop_loss is not None
            assert rec.stop_loss < rec.current_price
            assert rec.target_1 > rec.current_price
            assert rec.position_size_quote > 0
            assert rec.risk_reward_ratio >= Decimal("1.5")

        analyses = db.execute(select(AgentAnalysis)).scalars().all()
        agent_names = {a.agent_name for a in analyses}
        assert {"technical", "fundamental", "chart", "sentiment"} <= agent_names
        runs = db.execute(select(AgentRun)).scalars().all()
        assert runs[0].status.value == "completed"

    def test_wait_recommendation_stored_when_risk_rejected(self, db, clean_market_tables, demo_account, no_network_sentiment, no_network_fundamentals):
        pair = seed_uptrend(db)
        for _ in range(5):
            db.add(
                __import__("app.db.models", fromlist=["DemoPosition"]).DemoPosition(
                    account_id=demo_account.id,
                    trading_pair_id=pair.id,
                    symbol=pair.symbol,
                    status="open",
                    quantity_base=Decimal("50"),
                    avg_entry_price=Decimal("100"),
                    stop_loss=Decimal("90"),
                )
            )
        db.commit()
        summary = orchestrator.run_full_analysis(db, timeframe="4h", candidate_limit=3)
        assert summary["decisions"]
        record = summary["decisions"][0]
        assert record["risk_rejected"] or record["action"] in ("WAIT", "AVOID")

    def test_llm_interpretation_used_when_available(self, db, clean_market_tables, demo_account, no_network_sentiment, monkeypatch):
        from app.agents.llm import LLMClient
        from app.agents.schemas import AgentInterpretation

        class FakeLLM(LLMClient):
            def __init__(self):
                self.calls = 0

            @property
            def available(self):
                return True

            def interpret(self, role, evidence, response_model):
                self.calls += 1
                return AgentInterpretation(
                    verdict="bearish",
                    summary="Synthetic LLM bearish interpretation.",
                    key_points=["declining volume"],
                    risk_flags=["possible distribution"],
                    reliability="high",
                )

        fake = FakeLLM()
        monkeypatch.setattr(orchestrator, "get_llm", lambda: fake)
        seed_uptrend(db)
        summary = orchestrator.run_full_analysis(db, timeframe="4h", candidate_limit=3)
        assert fake.calls >= 4
        record = summary["decisions"][0]
        analyses = db.execute(select(AgentAnalysis)).scalars().all()
        assert any("Synthetic LLM" in (a.payload or {}).get("summary", "") for a in analyses)
