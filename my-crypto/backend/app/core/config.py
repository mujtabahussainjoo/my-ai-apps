from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_name: str = "AI Spot Crypto Trading Intelligence Platform"
    app_env: str = "dev"
    log_level: str = "INFO"

    secret_key: str = "dev-only-secret-change-me"
    encryption_key: str = "dev-only-encryption-change-me"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    cors_origins: str = "http://localhost:3000"

    database_url: str = "postgresql+psycopg://crypto:crypto_dev_password@localhost:5433/crypto_dev"
    redis_url: str = "redis://localhost:6380/0"

    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    llm_temperature: float = 0.2
    llm_timeout_seconds: int = 60
    agent_analysis_interval_minutes: int = 60
    scanner_interval_minutes: int = 15

    coingecko_api_key: str = ""
    coingecko_base_url: str = "https://api.coingecko.com/api/v3"
    crypto_scan_top_n: int = 200
    candle_timeframes: str = "15m,1h,4h,1d"
    candle_lookback_bars: int = 400
    exchange_id: str = "binance"
    exchange_fallbacks: str = "bybit,gate,mexc,binanceus,htx"
    market_cache_ttl_seconds: int = 60
    fundamental_refresh_hours: int = 24
    rate_limit_calls_per_minute: int = 25
    candle_sync_pairs_limit: int = 150
    min_pair_volume_usd: float = 5_000_000.0
    scan_top_candidates: int = 20
    news_rss_urls: str = ""
    agent_llm_top_n: int = 5

    demo_initial_balance: float = 10000.0
    risk_per_trade_pct: float = 0.5
    max_open_risk_pct: float = 2.0
    max_daily_trades: int = 10
    max_portfolio_exposure_pct: float = 60.0
    min_confidence_watchlist: float = 60.0
    min_confidence_trade: float = 70.0
    min_risk_reward_ratio: float = 1.5
    slippage_bps: float = 10.0
    taker_fee_bps: float = 10.0

    live_trading_enabled: bool = False
    live_trade_confirmation_required: bool = True
    live_max_order_usdt: float = 500.0

    daily_loss_limit_pct: float = 3.0
    circuit_breaker_loss_streak: int = 5

    max_param_changes_per_week: int = 3
    optimization_cooldown_minutes: int = 240
    rubric_adopt_required_streak: int = 2

    live_qual_min_trades: int = 100
    live_qual_min_days: int = 30
    live_qual_min_win_rate: float = 55.0
    live_qual_min_profit_factor: float = 1.3
    live_qual_max_drawdown_pct: float = 10.0

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def timeframe_list(self) -> list[str]:
        return [t.strip() for t in self.candle_timeframes.split(",") if t.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
