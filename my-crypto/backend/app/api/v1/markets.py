from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.core.config import settings
from app.core.deps import CurrentUser, DbSession
from app.db.models import (
    Cryptocurrency,
    MarketCandle,
    MarketSnapshot,
    TechnicalIndicator,
    TradingPair,
)
from app.schemas.market import (
    CandleOut,
    CoinBrief,
    FxRateOut,
    PairDetail,
    PairMarketRow,
    ScanCandidateOut,
    SyncOut,
)
from app.services import market_data

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/markets", tags=["markets"])


def _pair_rows(db: DbSession) -> list[PairMarketRow]:
    pairs = (
        db.execute(
            select(TradingPair)
            .options(joinedload(TradingPair.cryptocurrency))
            .where(TradingPair.quote_symbol == "USDT")
        )
        .unique()
        .scalars()
        .all()
    )
    pair_ids = [p.id for p in pairs]
    snapshots: dict = {}
    if pair_ids:
        snapshot_rows = (
            db.execute(
                select(MarketSnapshot)
                .where(MarketSnapshot.trading_pair_id.in_(pair_ids))
                .order_by(MarketSnapshot.trading_pair_id, MarketSnapshot.snapshot_at.desc())
                .distinct(MarketSnapshot.trading_pair_id)
            )
            .scalars()
            .all()
        )
        snapshots = {s.trading_pair_id: s for s in snapshot_rows}
    result = []
    for pair in pairs:
        snapshot = snapshots.get(pair.id)
        coin = pair.cryptocurrency
        result.append(
            PairMarketRow(
                pair_id=pair.id,
                symbol=pair.symbol,
                exchange_id=pair.exchange_id,
                base_symbol=pair.base_symbol,
                quote_symbol=pair.quote_symbol,
                is_eligible=pair.is_eligible,
                min_notional=pair.min_notional,
                price=snapshot.price if snapshot else None,
                change_pct_24h=snapshot.change_pct_24h if snapshot else None,
                volume_24h=snapshot.volume_24h if snapshot else None,
                spread_bps=snapshot.spread_bps if snapshot else None,
                liquidity_score=snapshot.liquidity_score if snapshot else None,
                snapshot_at=snapshot.snapshot_at if snapshot else None,
                scan=(snapshot.raw or {}).get("scan") if snapshot else None,
                coin=CoinBrief.model_validate(coin) if coin else None,
            )
        )
    return result


@router.get("/pairs", response_model=list[PairMarketRow])
def list_pairs(
    db: DbSession,
    current_user: CurrentUser,
    q: str | None = Query(None, max_length=60),
    eligible_only: bool = Query(True),
    sort: str = Query("volume", pattern="^(volume|rank|change|liquidity|symbol)$"),
    order: str = Query("desc", pattern="^(asc|desc)$"),
    limit: int = Query(50, ge=1, le=250),
    offset: int = Query(0, ge=0),
) -> list[PairMarketRow]:
    rows = _pair_rows(db)
    if q:
        lowered = q.lower()
        rows = [
            r
            for r in rows
            if lowered in r.symbol.lower()
            or (r.coin and lowered in r.coin.name.lower())
            or (r.coin and lowered in r.coin.symbol.lower())
        ]
    if eligible_only:
        rows = [r for r in rows if r.is_eligible]

    def sort_key(r: PairMarketRow):
        if sort == "volume":
            return r.volume_24h or 0
        if sort == "rank":
            return r.coin.market_cap_rank if r.coin and r.coin.market_cap_rank else 99999
        if sort == "change":
            return r.change_pct_24h or 0
        if sort == "liquidity":
            return r.liquidity_score or 0
        return r.symbol

    rows.sort(key=sort_key, reverse=(order == "desc"))
    return rows[offset : offset + limit]


@router.get("/pairs/{pair_id}", response_model=PairDetail)
def pair_detail(pair_id: str, db: DbSession, current_user: CurrentUser) -> PairDetail:
    pair = db.get(TradingPair, pair_id)
    if not pair:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pair not found")
    coin = pair.cryptocurrency
    snapshot = (
        db.execute(
            select(MarketSnapshot)
            .where(MarketSnapshot.trading_pair_id == pair.id)
            .order_by(MarketSnapshot.snapshot_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    indicators: dict = {}
    for timeframe in settings.timeframe_list:
        row = (
            db.execute(
                select(TechnicalIndicator)
                .where(
                    TechnicalIndicator.trading_pair_id == pair.id,
                    TechnicalIndicator.timeframe == timeframe,
                )
                .order_by(TechnicalIndicator.computed_at.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        if row:
            indicators[timeframe] = {
                "computed_at": row.computed_at.isoformat(),
                "rsi_14": row.rsi_14,
                "macd": row.macd,
                "macd_signal": row.macd_signal,
                "macd_histogram": row.macd_histogram,
                "ema_9": row.ema_9,
                "ema_21": row.ema_21,
                "ema_50": row.ema_50,
                "ema_200": row.ema_200,
                "sma_50": row.sma_50,
                "sma_200": row.sma_200,
                "bb_upper": row.bb_upper,
                "bb_middle": row.bb_middle,
                "bb_lower": row.bb_lower,
                "atr_14": row.atr_14,
                "vwap": row.vwap,
                "adx_14": row.adx_14,
                "obv": row.obv,
                "volume_ma_20": row.volume_ma_20,
                "analysis": row.analysis,
            }
    latest_snapshot = None
    if snapshot:
        latest_snapshot = {
            "price": snapshot.price,
            "change_pct_24h": snapshot.change_pct_24h,
            "volume_24h": snapshot.volume_24h,
            "spread_bps": snapshot.spread_bps,
            "liquidity_score": snapshot.liquidity_score,
            "snapshot_at": snapshot.snapshot_at.isoformat(),
            "raw": snapshot.raw,
        }
    return PairDetail(
        pair_id=pair.id,
        symbol=pair.symbol,
        exchange_id=pair.exchange_id,
        base_symbol=pair.base_symbol,
        quote_symbol=pair.quote_symbol,
        coin=CoinBrief.model_validate(coin) if coin else None,
        latest_snapshot=latest_snapshot,
        indicators_by_timeframe=indicators,
    )


@router.get("/pairs/{pair_id}/fundamentals")
def pair_fundamentals(pair_id: str, db: DbSession, current_user: CurrentUser) -> dict:
    from app.services.analysis import fundamental_evidence

    pair = db.get(TradingPair, pair_id)
    if not pair:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pair not found")
    if pair.cryptocurrency is None:
        raise HTTPException(status_code=404, detail="No cryptocurrency mapped to this pair")
    return fundamental_evidence(db, pair.cryptocurrency)


@router.get("/pairs/{pair_id}/technical")
def pair_technical(pair_id: str, db: DbSession, current_user: CurrentUser) -> dict:
    from app.services.analysis import technical_evidence

    pair = db.get(TradingPair, pair_id)
    if not pair:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pair not found")
    return technical_evidence(db, pair)


@router.get("/pairs/{pair_id}/candles", response_model=list[CandleOut])
def pair_candles(
    pair_id: str,
    db: DbSession,
    current_user: CurrentUser,
    timeframe: str = Query("1h", pattern="^(15m|1h|4h|1d)$"),
    limit: int = Query(200, ge=10, le=1000),
) -> list[CandleOut]:
    rows = (
        db.execute(
            select(MarketCandle)
            .where(
                MarketCandle.trading_pair_id == pair_id,
                MarketCandle.timeframe == timeframe,
            )
            .order_by(MarketCandle.open_time.desc())
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return [CandleOut.model_validate(r) for r in reversed(rows)]


@router.get("/scan/latest", response_model=list[ScanCandidateOut])
def latest_scan(db: DbSession, current_user: CurrentUser) -> list[ScanCandidateOut]:
    snapshots = (
        db.execute(
            select(MarketSnapshot)
            .where(MarketSnapshot.raw["scan"].astext.is_not(None))
            .order_by(MarketSnapshot.trading_pair_id, MarketSnapshot.snapshot_at.desc())
            .distinct(MarketSnapshot.trading_pair_id)
        )
        .scalars()
        .all()
    )
    candidates: list[tuple[float, ScanCandidateOut]] = []
    for snapshot in snapshots:
        scan = (snapshot.raw or {}).get("scan")
        if not scan:
            continue
        pair = db.get(TradingPair, snapshot.trading_pair_id)
        if pair is None:
            continue
        analysis = scan.get("analysis", {})
        candidates.append(
            (
                float(scan.get("score") or 0),
                ScanCandidateOut(
                    symbol=pair.symbol,
                    pair_id=str(pair.id),
                    cryptocurrency_id=str(pair.cryptocurrency_id) if pair.cryptocurrency_id else None,
                    price=snapshot.price,
                    change_pct_24h=snapshot.change_pct_24h,
                    volume_24h_usd=snapshot.volume_24h,
                    liquidity_score=snapshot.liquidity_score or 0,
                    rel_volume=scan.get("rel_volume"),
                    volatility_pct=analysis.get("atr_pct"),
                    trend=scan.get("trend", "unknown"),
                    rsi_14=analysis.get("rsi_14"),
                    adx_14=analysis.get("adx_14"),
                    unusual_volume=bool(scan.get("unusual_volume")),
                    volatility_expansion=bool(scan.get("volatility_expansion")),
                    breakout=bool(scan.get("breakout")),
                    consolidation=bool(scan.get("consolidation")),
                    scan_score=float(scan.get("score") or 0),
                    reasons=scan.get("reasons", []),
                    analysis=analysis,
                ),
            )
        )
    candidates.sort(key=lambda t: t[0], reverse=True)
    return [c for _, c in candidates[: settings.scan_top_candidates]]


@router.get("/fx-rate", response_model=FxRateOut)
def fx_rate(current_user: CurrentUser) -> FxRateOut:
    from app.services.fx import get_usd_inr_rate

    try:
        return FxRateOut(**get_usd_inr_rate())
    except Exception as exc:  # noqa: BLE001
        logger.warning("fx rate unavailable: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="FX rate unavailable, try again shortly",
        ) from exc


@router.post("/sync", response_model=SyncOut)
def trigger_sync(
    db: DbSession,
    current_user: CurrentUser,
    include_candles: bool = Query(True),
    include_scan: bool = Query(True),
) -> SyncOut:
    from app.workers.tasks import scan_market_task, sync_universe_task, update_candles_task

    dispatched = []
    try:
        result = sync_universe_task.delay()
        dispatched.append(result.id)
        if include_candles:
            dispatched.append(update_candles_task.delay().id)
        if include_scan:
            dispatched.append(scan_market_task.delay().id)
        return SyncOut(task_id=dispatched[0], mode="celery", summary={"tasks": len(dispatched)})
    except Exception as exc:
        logger.warning("celery dispatch failed (%s), running inline", exc)
        summary = market_data.sync_universe(db)
        if include_candles:
            summary["candles"] = market_data.update_candles(db)
        if include_scan:
            from app.services.scanner import scan_market

            summary["scan_count"] = len(scan_market(db))
        return SyncOut(task_id=None, mode="inline", summary=summary)
