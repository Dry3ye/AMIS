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
    lm_studio: { status: string; model: string; required: boolean };
  };
}

export interface BacktestResult {
  run_id: string;
  strategy: string;
  bars: number;
  fills: number;
  metrics: Record<string, number>;
}
