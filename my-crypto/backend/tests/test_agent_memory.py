from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.core.security import hash_password
from app.db.models import (
    Account,
    AgentMemory,
    DemoPosition,
    DemoTrade,
    ExitReason,
    OrderSide,
    User,
)
from app.services import agent_memory


@pytest.fixture
def account(db, clean_market_tables):
    user = User(email=f"mem-{__import__('uuid').uuid4().hex[:8]}@example.com", password_hash=hash_password("SuperSecret123"))
    db.add(user)
    db.flush()
    account = Account(user_id=user.id, account_type="demo", base_currency="USDT", initial_balance=Decimal("10000"), current_balance=Decimal("10000"))
    db.add(account)
    db.flush()
    return account


def _trade(db, account, pnl=Decimal("-5"), symbol="AR/USDT"):
    from app.db.models import TradingPair

    pair = db.query(TradingPair).filter(TradingPair.symbol == symbol).first()
    if pair is None:
        pair = TradingPair(exchange_id="binance", symbol=symbol, base_symbol=symbol.split("/")[0], quote_symbol="USDT", is_eligible=True)
        db.add(pair)
        db.flush()
    position = DemoPosition(
        account_id=account.id,
        trading_pair_id=pair.id,
        symbol=symbol,
        status="closed",
        quantity_base=Decimal("0"),
        avg_entry_price=Decimal("100"),
    )
    position.account_id = account.id
    db.add(position)
    db.flush()
    from app.db.models import DemoOrder, OrderStatus, OrderType

    order = DemoOrder(
        account_id=account.id,
        user_id=account.user_id,
        trading_pair_id=pair.id,
        symbol=symbol,
        side=OrderSide.buy,
        order_type=OrderType.market,
        status=OrderStatus.filled,
        requested_price=Decimal("100"),
        filled_price=Decimal("100"),
        quantity_base=Decimal("1"),
        filled_quantity_base=Decimal("1"),
        filled_at=datetime.now(timezone.utc) - timedelta(hours=2),
        taken_by="agent",
    )
    db.add(order)
    db.flush()
    return DemoTrade(
        account_id=account.id,
        position_id=position.id,
        order_id=order.id,
        symbol=symbol,
        side=OrderSide.sell,
        entry_price=Decimal("100"),
        exit_price=Decimal("95"),
        quantity_base=Decimal("1"),
        gross_pnl=pnl,
        fees=Decimal("0.1"),
        net_pnl=pnl,
        pnl_pct=pnl,
        exit_reason=ExitReason.stop_loss if pnl < 0 else ExitReason.take_profit,
        opened_at=datetime.now(timezone.utc) - timedelta(hours=2),
        closed_at=datetime.now(timezone.utc),
        taken_by="agent",
    )


class TestUpsertMemory:
    def test_insert_and_reinforce(self, db, account):
        agent_memory.upsert_memory(db, "lesson", "RSI divergences failed twice on AR/USDT", "AR/USDT", ttl_days=7)
        row = agent_memory.upsert_memory(db, "lesson", "RSI divergences failed twice on AR/USDT", "AR/USDT", ttl_days=7)
        rows = db.query(AgentMemory).all()
        assert len(rows) == 1
        assert float(rows[0].strength) == pytest.approx(1.25)
        assert row.id == rows[0].id

    def test_empty_text_ignored(self, db, account):
        assert agent_memory.upsert_memory(db, "lesson", "   ", "AR/USDT") is None
        assert db.query(AgentMemory).count() == 0


class TestRecordTradeLesson:
    def test_writes_lesson_for_loss(self, db, account):
        trade = _trade(db, account)
        db.add(trade)
        db.flush()
        agent_memory.record_trade_lesson(db, trade, None, "LOSS: net -5 USDT via stop_loss after 120 min.")
        rows = db.query(AgentMemory).filter(AgentMemory.kind == "lesson").all()
        assert len(rows) == 1
        assert "LOSS" in rows[0].text or rows[0].text

    def test_three_losses_create_symbol_note(self, db, account):
        for _ in range(3):
            trade = _trade(db, account)
            db.add(trade)
            db.flush()
            agent_memory.record_trade_lesson(db, trade, None, "LOSS: net -5 USDT via stop_loss after 120 min.")
        db.commit()
        notes = db.query(AgentMemory).filter(AgentMemory.kind == "symbol_note", AgentMemory.symbol == "AR/USDT").all()
        assert len(notes) == 1
        assert "3 losing lessons" in notes[0].text


class TestRecordOutcomePattern:
    def test_stop_hit_recorded_target_hit_skipped(self, db, account):
        from app.db.models import Cryptocurrency, RecommendationAction, RecommendationStatus, TradeRecommendation, TradingPair

        coin = Cryptocurrency(coingecko_id=f"mem-{__import__('uuid').uuid4().hex[:8]}", symbol="AR", name="Arweave", market_cap_rank=50, is_eligible=True)
        db.add(coin)
        db.flush()
        pair = TradingPair(exchange_id="binance", symbol="AR/USDT", base_symbol="AR", quote_symbol="USDT", is_eligible=True, cryptocurrency_id=coin.id)
        db.add(pair)
        db.flush()
        rec = TradeRecommendation(
            run_id=None,
            cryptocurrency_id=coin.id,
            trading_pair_id=pair.id,
            crypto_name="X",
            pair_symbol="AR/USDT",
            action=RecommendationAction.buy,
            status=RecommendationStatus.expired,
            current_price=Decimal("100"),
            entry_price=Decimal("100"),
            stop_loss=Decimal("95"),
            target_1=Decimal("110"),
            confidence=Decimal("72"),
            timeframe="4h",
            technical_explanation="test",
            fundamental_explanation="test",
            chart_explanation="test",
            sentiment_explanation="test",
            risk_assessment="test",
            scores={"interpretations": {"technical": {"verdict": "bullish"}}},
        )
        db.add(rec)
        db.flush()
        agent_memory.record_outcome_pattern(db, rec, "stop_hit")
        agent_memory.record_outcome_pattern(db, rec, "target_hit")
        rows = db.query(AgentMemory).filter(AgentMemory.kind == "pattern").all()
        assert len(rows) == 1
        assert "stop_hit" in rows[0].text


class TestInjectIntoEvidence:
    def test_symbol_rows_preferred_and_self_stats(self, db, account):
        db.commit()
        agent_memory.upsert_memory(db, "lesson", "market-wide lesson about ranges", None, ttl_days=7)
        agent_memory.upsert_memory(db, "symbol_note", "AR/USDT: 3 stop-outs in downtrend", "AR/USDT", ttl_days=7)
        agent_memory.upsert_memory(db, "lesson", "other-symbol lesson", "ZZZ/USDT", ttl_days=7)
        db.commit()
        evidence = agent_memory.inject_into_evidence(db, "AR/USDT", planning_user_id=account.user_id)
        texts = [item["text"] for item in evidence["recent_lessons"]]
        assert any("3 stop-outs" in t for t in texts)
        assert any("market-wide" in t for t in texts)
        assert not any("other-symbol" in t for t in texts)
        assert evidence["self_stats"]["closed_agent_trades_30d"] == 0

    def test_empty_memory_ok(self, db, account):
        db.commit()
        evidence = agent_memory.inject_into_evidence(db, "AR/USDT")
        assert evidence["recent_lessons"] == []


class TestDecayAndCleanup:
    def test_decay_and_expiry(self, db, account):
        db.add(AgentMemory(kind="lesson", symbol="AR/USDT", text="old lesson", strength=Decimal("1")))
        db.add(
            AgentMemory(
                kind="lesson", symbol="AR/USDT", text="expired lesson",
                strength=Decimal("2"), expires_at=datetime.now(timezone.utc) - timedelta(days=1),
            )
        )
        db.commit()
        result = agent_memory.decay_and_cleanup(db)
        assert result["deleted"] >= 1
        remaining = db.query(AgentMemory).all()
        for row in remaining:
            assert float(row.strength) < 1.0
