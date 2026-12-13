export type RunStatus = "running" | "completed" | "failed";

export interface Run {
  run_id: string;
  run_type: "backtest" | "replay" | "live";
  strategy: string;
  status: RunStatus;
  started_at: string;
  finished_at: string | null;
  metadata: Record<string, unknown>;
}

export interface RunEvent {
  event_id: string;
  event_type: string;
  occurred_at: string;
  aggregate_id: string;
  payload: Record<string, unknown>;
}

export interface RunDetail extends Run {
  dataset_id: string | null;
  events: RunEvent[];
}

export interface JournalEntry {
  entry_id: string;
  entry_type: string;
  run_id: string;
  strategy: string | null;
  symbol: string | null;
  side: string | null;
  pnl: number | null;
  total_trades: number | null;
  total_pnl: number | null;
  expectancy: number | null;
  win_rate: number | null;
  profit_factor: number | null;
  sharpe: number | null;
  max_drawdown: number | null;
  created_at: string;
}

export interface Strategy {
  name: string;
  description: string;
  version: string;
  parameters: Record<string, unknown>;
}

export interface Dataset {
  dataset_id: string;
  symbol: string;
  timeframe: string;
  source: string;
  rows: number;
  registered_at: string;
}

export interface Health {
  status: "ok" | "unavailable";
  version: string;
  checks: {
    database: { status: string };
    migrations: { status: string; applied: number[] };
  };
}

export interface BacktestResult {
  run_id: string;
  strategy: string;
  bars: number;
  fills: number;
  metrics: Record<string, number>;
}

/** Sanitized snapshot from the optional read-only demo gateway. */
export interface Mt5DemoSnapshot {
  status: "not_configured" | "unavailable" | "blocked" | "connected";
  reason: string;
  captured_at: string | null;
  account: {
    mode: "demo";
    login_suffix: string | null;
    currency: string;
    balance: number;
    equity: number;
    profit: number;
    account_trading_allowed: false;
    terminal_trading_allowed: false;
    external_api_trading_disabled: true;
    dll_import_allowed: false;
  } | null;
  quotes: {
    symbol: string;
    bid: number | null;
    ask: number | null;
    digits: number | null;
    time: string | null;
  }[];
  positions: {
    ticket: string;
    symbol: string;
    side: "buy" | "sell";
    volume: number;
    open_price: number;
    current_price: number;
    profit: number;
    digits: number | null;
    opened_at: string | null;
  }[];
}

/* ------------------------------------------------------------------ */
/* Session research (5-minute London / New York experiments)           */
/* ------------------------------------------------------------------ */

export type SessionName = "London" | "NewYork";
export type SessionModel = "opening_break" | "trend_pullback" | "sweep_reclaim";

export interface ValidationReport {
  status: "valid" | "invalid";
  valid: boolean;
  rows: number;
  missing_bars: number;
  scheduled_closures: number;
  errors: string[];
  warnings: string[];
  [key: string]: unknown;
}

export interface DatasetSpec {
  dataset_id: string;
  instrument_id: string;
  timeframe: string;
  source: string;
  source_name?: string | null;
  source_checksum: string;
  rows: number;
  first_ts: string;
  last_ts: string;
  tick_size: number;
  multiplier: number;
  quantity_step: number;
  minimum_quantity: number;
  quote_currency: string;
  [key: string]: unknown;
}

export interface ImportResult {
  dataset_id: string;
  instrument_id: string;
  provider_symbol: string;
  timeframe: string;
  rows: number;
  checksum: string;
  first_ts: string;
  last_ts: string;
  validation: ValidationReport;
  spec: DatasetSpec;
}

export interface DatasetSummary {
  dataset_id: string;
  symbol: string;
  timeframe: string;
  source: string;
  rows: number;
  first_ts: string | null;
  last_ts: string | null;
  checksum: string | null;
}

export interface ModelStats {
  trades: number;
  wins: number;
  net_pnl: number;
  gross_pnl: number;
  win_rate: number | null;
  expectancy_r: number | null;
  [key: string]: unknown;
}

export interface SessionStats {
  eligible: number;
  traded: number;
  skipped: number;
  invalid: number;
  coverage: number | null;
  [key: string]: unknown;
}

export interface SessionReport {
  instrument_id: string;
  model: string;
  status: "completed" | "incomplete" | "failed";
  execution_mode: string;
  trade_count: number;
  gross_pnl: number;
  total_costs: number;
  net_pnl: number;
  win_rate: number | null;
  profit_factor: number | null;
  expectancy_r: number | null;
  max_closed_drawdown: number | null;
  max_intrabar_drawdown: number | null;
  coverage: number | null;
  cost_breakdown: { spread: number; slippage: number; fees: number; [key: string]: number };
  by_model: Record<string, ModelStats>;
  sessions: SessionStats & { by_name: Record<string, SessionStats> };
  equity_curve: { time: string; equity: number }[];
  [key: string]: unknown;
}

export interface SessionManifest {
  instrument_id: string;
  timeframe: string;
  model: string;
  strategy: string;
  strategy_version: string;
  dataset: {
    dataset_id: string | null;
    source: string;
    source_checksum: string;
    rows: number;
    is_fixture: boolean;
    spec: DatasetSpec | null;
  };
  costs: { spread_price: number; slippage_price: number; slippage_bps: number; fee_per_fill_usd: number };
  sizing: Record<string, unknown>;
  execution: Record<string, unknown>;
  evaluation: Record<string, unknown>;
  [key: string]: unknown;
}

export interface StoredEnvelope<T> {
  run_id: string;
  status?: string;
  config_hash?: string;
  created_at: string;
  report?: T;
  manifest?: T;
}

export interface SessionRunResponse {
  run_id: string;
  status: "completed" | "incomplete" | "failed";
  bars: number;
  trades: number;
  report: SessionReport;
  manifest: SessionManifest;
}

export interface TradeRow {
  trade_index: number;
  instrument_id: string;
  model: SessionModel;
  side: "long" | "short";
  session_name: SessionName;
  session_date: string;
  signal_time: string;
  entry_time: string;
  exit_time: string;
  entry_price: number;
  exit_price: number;
  stop_price: number;
  target_price: number;
  quantity: number;
  multiplier: number;
  gross_pnl: number;
  spread_cost: number;
  slippage_cost: number;
  fees: number;
  net_pnl: number;
  planned_risk: number | null;
  realised_risk: number | null;
  net_r: number | null;
  exit_reason: string;
  flags: string[];
  [key: string]: unknown;
}

export interface SessionRunDetail {
  run_id: string;
  manifest: StoredEnvelope<SessionManifest>;
  report: StoredEnvelope<SessionReport>;
  trades: TradeRow[];
  sessions: Record<string, unknown>[];
}
