export interface CoinBrief {
  id: string;
  coingecko_id: string;
  symbol: string;
  name: string;
  image_url: string | null;
  market_cap_rank: number | null;
  is_eligible: boolean;
  excluded_reason: string | null;
}

export interface PairRow {
  pair_id: string;
  symbol: string;
  exchange_id: string;
  base_symbol: string;
  quote_symbol: string;
  is_eligible: boolean;
  min_notional: string | null;
  price: string | null;
  change_pct_24h: string | null;
  volume_24h: string | null;
  spread_bps: string | null;
  liquidity_score: string | null;
  snapshot_at: string | null;
  scan: {
    score: number;
    trend: string;
    rel_volume?: number;
    unusual_volume?: boolean;
    volatility_expansion?: boolean;
    breakout?: boolean;
    consolidation?: boolean;
    reasons?: string[];
  } | null;
  coin: CoinBrief | null;
}

export interface Candle {
  open_time: string;
  open: string;
  high: string;
  low: string;
  close: string;
  volume: string;
  closed: boolean;
}

export interface ScanCandidate {
  symbol: string;
  pair_id: string;
  cryptocurrency_id: string | null;
  price: string;
  change_pct_24h: string | null;
  volume_24h_usd: string | null;
  liquidity_score: number;
  rel_volume: number | null;
  volatility_pct: number | null;
  trend: string;
  rsi_14: number | null;
  adx_14: number | null;
  unusual_volume: boolean;
  volatility_expansion: boolean;
  breakout: boolean;
  consolidation: boolean;
  scan_score: number;
  reasons: string[];
  analysis: Record<string, unknown>;
}

export interface Recommendation {
  id: string;
  pair_symbol: string;
  crypto_name: string;
  action: "STRONG_BUY" | "BUY" | "WAIT" | "HOLD" | "AVOID" | "EXIT";
  status: string;
  current_price: string;
  entry_price: string | null;
  entry_range_low: string | null;
  entry_range_high: string | null;
  stop_loss: string | null;
  target_1: string | null;
  target_2: string | null;
  risk_reward_ratio: string | null;
  position_size_quote: string | null;
  confidence: string;
  timeframe: string;
  expected_holding_period: string | null;
  technical_explanation: string;
  fundamental_explanation: string | null;
  chart_explanation: string | null;
  sentiment_explanation: string | null;
  risk_assessment: string | null;
  invalidation_conditions: string[] | null;
  data_sources: { provider: string; detail?: string }[] | null;
  scores: Record<string, unknown> | null;
  expires_at: string | null;
  created_at: string;
}

export interface Order {
  id: string;
  symbol: string;
  side: string;
  order_type: string;
  status: string;
  requested_price: string | null;
  filled_price: string | null;
  quantity_base: string;
  filled_quantity_base: string;
  quote_amount: string | null;
  fee: string;
  stop_loss: string | null;
  take_profit: string | null;
  recommendation_id: string | null;
  taken_by: "manual" | "agent";
  created_at: string;
  filled_at: string | null;
}

export interface Position {
  id: string;
  symbol: string;
  status: string;
  quantity_base: string;
  avg_entry_price: string;
  stop_loss: string | null;
  take_profit: string | null;
  realized_pnl: string;
  mark_price: string | null;
  value: string | null;
  unrealized_pnl: string | null;
  recommendation_id: string | null;
  taken_by: "manual" | "agent";
  opened_at: string;
  closed_at: string | null;
}

export interface Trade {
  id: string;
  symbol: string;
  side: string;
  entry_price: string;
  exit_price: string;
  quantity_base: string;
  gross_pnl: string;
  fees: string;
  net_pnl: string;
  pnl_pct: string;
  exit_reason: string;
  taken_by: "manual" | "agent";
  opened_at: string;
  closed_at: string;
}

export interface Valuation {
  account_id: string;
  account_type: string;
  cash_balance: string;
  positions_value: string;
  total_value: string;
  unrealized_pnl: string;
  realized_pnl_cumulative: string;
  open_positions: {
    position_id: string;
    symbol: string;
    quantity_base: string;
    avg_entry_price: string;
    mark_price: string;
    value: string;
    unrealized_pnl: string;
    stop_loss: string | null;
    take_profit: string | null;
  }[];
}

export interface Performance {
  account_id: string;
  account_type: string;
  total_value: string;
  cash_balance: string;
  positions_value: string;
  unrealized_pnl: string;
  realized_pnl_total: string;
  daily_pnl: string;
  weekly_pnl: string;
  monthly_pnl: string;
  total_pnl: string;
  win_rate: string;
  profit_factor: string;
  avg_winning_trade: string;
  avg_losing_trade: string;
  max_drawdown_pct: string;
  sharpe_ratio: string;
  sortino_ratio: string;
  trades_count: number;
  avg_risk_reward: string | null;
  equity_curve: { t: string; v: string }[];
  by_symbol: { key: string; trades: number; net_pnl: string; win_rate: string }[];
  by_exit_reason: { key: string; trades: number; net_pnl: string; win_rate: string }[];
  by_taken_by: { key: string; trades: number; net_pnl: string; win_rate: string }[];
}

export interface AgentRun {
  id: string;
  run_type: string;
  trigger: string;
  status: string;
  started_at: string;
  finished_at: string | null;
  summary: Record<string, unknown> | null;
  error: string | null;
}

export interface AgentRunDetail extends AgentRun {
  analyses: {
    agent_name: string;
    verdict: string | null;
    score: string | null;
    payload: Record<string, unknown> | null;
    created_at: string;
  }[];
}

export interface RiskSettings {
  risk_per_trade_pct: string;
  max_open_risk_pct: string;
  max_daily_trades: number;
  max_portfolio_exposure_pct: string;
  min_confidence_watchlist: string;
  min_confidence_trade: string;
  min_risk_reward_ratio: string;
  slippage_bps: string;
  taker_fee_bps: string;
  updated_at: string;
}

export interface BacktestSummary {
  id: string;
  name: string;
  pair_symbols: string[];
  timeframe: string;
  status: string;
  created_at: string;
  finished_at: string | null;
  results: {
    pair_symbol: string;
    total_return_pct: string;
    trades_count: number;
    win_rate: string;
    profit_factor: string;
    max_drawdown_pct: string;
  }[];
}

export interface BacktestDetail extends BacktestSummary {
  params: Record<string, unknown>;
  errors: string[] | null;
  results: {
    pair_symbol: string;
    total_return_pct: string;
    net_profit: string;
    win_rate: string;
    profit_factor: string;
    avg_winning_trade: string;
    avg_losing_trade: string;
    max_drawdown_pct: string;
    sharpe_ratio: string;
    sortino_ratio: string;
    trades_count: number;
    avg_holding_seconds: number;
    fees_paid: string;
    initial_capital: string;
    equity_curve: { t: string; v: number }[];
    monthly_returns: { month: string; net_pnl: number }[];
    trades: {
      entry_time: string;
      exit_time: string;
      entry_price: number;
      exit_price: number;
      net_pnl: number;
      pnl_pct: number;
      bars_held: number;
      exit_reason: string;
    }[];
  }[];
}

export interface LiveStatus {
  globally_enabled: boolean;
  account_trading_enabled: boolean;
  confirmation_required: boolean;
  max_order_usdt: string;
  connections: {
    id: string;
    exchange_id: string;
    label: string;
    status: string;
    permissions_note: string | null;
    last_checked_at: string | null;
    created_at: string;
  }[];
}

export interface LiveOrder {
  id: string;
  symbol: string;
  side: string;
  order_type: string;
  status: string;
  requested_price: string | null;
  filled_price: string | null;
  quantity_base: string;
  filled_quantity_base: string;
  quote_amount: string | null;
  fee: string;
  exchange_order_id: string | null;
  created_at: string;
  filled_at: string | null;
}

export interface LiveTrade {
  id: string;
  symbol: string;
  side: string;
  entry_price: string;
  exit_price: string;
  quantity_base: string;
  fees: string;
  net_pnl: string;
  tx_hash: string | null;
  opened_at: string;
  closed_at: string;
}

export interface PairDetail {
  pair_id: string;
  symbol: string;
  exchange_id: string;
  base_symbol: string;
  quote_symbol: string;
  coin: CoinBrief | null;
  latest_snapshot: {
    price: string;
    change_pct_24h: string | null;
    volume_24h: string | null;
    spread_bps: string | null;
    liquidity_score: string | null;
    snapshot_at: string;
    raw: Record<string, unknown> | null;
  } | null;
  indicators_by_timeframe: Record<
    string,
    {
      computed_at: string;
      rsi_14: string | null;
      macd: string | null;
      macd_signal: string | null;
      macd_histogram: string | null;
      ema_9: string | null;
      ema_21: string | null;
      ema_50: string | null;
      ema_200: string | null;
      sma_50: string | null;
      sma_200: string | null;
      bb_upper: string | null;
      bb_middle: string | null;
      bb_lower: string | null;
      atr_14: string | null;
      vwap: string | null;
      adx_14: string | null;
      obv: string | null;
      volume_ma_20: string | null;
      analysis: Record<string, unknown> | null;
    }
  >;
}
