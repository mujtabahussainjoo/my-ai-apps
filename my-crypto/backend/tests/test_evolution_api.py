from decimal import Decimal
from uuid import uuid4

import pytest

from app.core.security import hash_password
from app.db.models import (
    Account,
    DemoPosition,
    DemoTrade,
    ExitReason,
    OrderSide,
    StrategyOptimization,
    StrategyWeights,
    User,
)


def _seed_adoptions(db, user):
    """An applied rubric optimization with a previous-state snapshot."""
    db.add(
        StrategyOptimization(
            user_id=user.id,
            applied=True,
            reason="rubric optimizer verdict: adopt — adopted",
            proposed_params={
                "kind": "rubric",
                "verdict": "adopt",
                "weights": {"technical": 0.4, "fundamental": 0.2, "chart": 0.15, "sentiment": 0.1, "liquidity": 0.15},
                "threshold": 75.0,
                "previous": {
                    "weights": {"technical": 0.35, "fundamental": 0.25, "chart": 0.15, "sentiment": 0.1, "liquidity": 0.15},
                    "min_confidence_trade": 70.0,
                    "version": 1,
                    "rule_params": None,
                    "rule_profile_version": None,
                },
            },
            baseline_metrics={},
            candidate_metrics={},
        )
    )
    db.add(
        StrategyWeights(
            user_id=user.id,
            weights={"technical": 0.4, "fundamental": 0.2, "chart": 0.15, "sentiment": 0.1, "liquidity": 0.15},
            min_confidence_trade=Decimal("75"),
            version=2,
        )
    )
    db.commit()


def test_evolution_status_endpoint(clean_market_tables, client, auth_headers, db, current_user):
    user = current_user
    account = db.query(Account).filter(Account.user_id == user.id, Account.account_type == "demo").one()
    _seed_adoptions(db, user)

    resp = client.get("/api/v1/agents/evolution", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["weights"]["technical"] == pytest.approx(0.4)
    assert data["weights_version"] == 2
    assert data["weights_adopted"] is True
    assert data["min_confidence_trade_override"] == 75.0
    assert data["optimizations"][0]["applied"] is True
    assert "previous" in data["optimizations"][0]["proposed_params"]
    assert data["agent_state"] in ("running", "paused", "stopped")


def test_rollback_endpoint_restores_previous(clean_market_tables, client, auth_headers, db, current_user):
    from app.services.agent_runtime import rollback_last_adoption

    user = current_user
    account = db.query(Account).filter(Account.user_id == user.id, Account.account_type == "demo").one()
    _seed_adoptions(db, user)

    resp = client.post("/api/v1/agents/evolution/rollback", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["rolled_back"] is True

    row = db.query(StrategyWeights).filter(StrategyWeights.user_id == user.id).one()
    assert row.weights["technical"] == pytest.approx(0.35)
    assert row.version == 1

    resp = client.post("/api/v1/agents/evolution/rollback", headers=auth_headers)
    assert resp.status_code == 404  # nothing left to roll back
