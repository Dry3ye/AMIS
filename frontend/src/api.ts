import type {
  DatasetSpec,
  DatasetSummary,
  Health,
  ImportResult,
  Mt5DemoSnapshot,
  SessionModel,
  SessionRunDetail,
  SessionRunResponse,
  ValidationReport,
} from "./types";

export const API_BASE = "/api/v1";

async function errorDetail(response: Response): Promise<string> {
  try {
    const body = await response.json();
    if (typeof body.detail === "string") return body.detail;
    if (Array.isArray(body.detail)) {
      const messages = body.detail.map((item: { loc?: unknown[]; msg?: unknown }) => {
        const field = item.loc?.slice(1).join(".");
        return typeof item.msg === "string" ? `${field ? `${field}: ` : ""}${item.msg}` : "Invalid input";
      });
      if (messages.length) return messages.join("; ");
    }
    return typeof body.title === "string" ? body.title : `${response.status} ${response.statusText}`;
  } catch {
    return `${response.status} ${response.statusText}`;
  }
}

export async function requestJson<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, options);
  } catch (error) {
    if (options.signal?.aborted) throw error;
    throw new Error("Could not reach the API. Check the backend and try again.");
  }
  if (!response.ok) throw new Error(await errorDetail(response));
  return response.json() as Promise<T>;
}

/** A 503 is a valid readiness report, not a transport failure. */
export async function requestHealth(signal: AbortSignal): Promise<Health> {
  const response = await fetch(`${API_BASE}/health`, { signal });
  if (!response.ok && response.status !== 503) throw new Error(await errorDetail(response));
  const report = await response.json() as Partial<Health>;
  if ((report.status !== "ok" && report.status !== "unavailable") || !report.checks) {
    throw new Error("Invalid health response");
  }
  return report as Health;
}

function object(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
function finite(value: unknown): value is number { return typeof value === "number" && Number.isFinite(value); }
function nullableString(value: unknown): boolean { return value === null || typeof value === "string"; }
function nullableNumber(value: unknown): boolean { return value === null || finite(value); }

export class InvalidDemoSnapshot extends Error {}

/** Defense in depth: never render account data from an unverified response. */
export async function requestMt5Demo(signal: AbortSignal): Promise<Mt5DemoSnapshot> {
  const data = await requestJson<unknown>("/mt5-demo/snapshot", { signal, cache: "no-store" });
  if (!object(data) || typeof data.status !== "string"
    || !["connected", "blocked", "unavailable", "not_configured"].includes(data.status)
    || typeof data.reason !== "string" || !nullableString(data.captured_at)
    || !Array.isArray(data.quotes) || data.quotes.length > 12
    || !Array.isArray(data.positions) || data.positions.length > 100) {
    throw new InvalidDemoSnapshot("Invalid demo snapshot");
  }
  if (data.status !== "connected") {
    if (data.reason === "ready" || (data.status === "not_configured" && data.reason !== "not_configured")
      || data.account !== null || data.captured_at !== null || data.quotes.length || data.positions.length) {
      throw new InvalidDemoSnapshot("Unverified demo snapshot");
    }
  } else {
    const account = data.account;
    if (data.reason !== "ready" || typeof data.captured_at !== "string" || !object(account) || account.mode !== "demo"
      || account.account_trading_allowed !== false || account.terminal_trading_allowed !== false
      || account.external_api_trading_disabled !== true || account.dll_import_allowed !== false
      || !nullableString(account.login_suffix) || typeof account.currency !== "string"
      || !finite(account.balance) || !finite(account.equity) || !finite(account.profit)) {
      throw new InvalidDemoSnapshot("Unverified demo snapshot");
    }
    if (!data.quotes.every((quote: unknown) => object(quote) && typeof quote.symbol === "string"
      && nullableNumber(quote.bid) && nullableNumber(quote.ask) && nullableNumber(quote.digits) && nullableString(quote.time))
      || !data.positions.every((position: unknown) => object(position) && typeof position.ticket === "string"
        && typeof position.symbol === "string" && (position.side === "buy" || position.side === "sell")
        && finite(position.volume) && finite(position.open_price) && finite(position.current_price)
        && finite(position.profit) && nullableNumber(position.digits) && nullableString(position.opened_at))) {
      throw new InvalidDemoSnapshot("Invalid demo snapshot");
    }
  }
  return data as unknown as Mt5DemoSnapshot;
}

/* ------------------------------------------------------------------ */
/* Session research                                                    */
/* ------------------------------------------------------------------ */

export interface RunInput {
  instrument_id: "XAUUSD" | "US30" | "US100" | "GBPUSD" | "EURUSD";
  dataset_id: string | null;
  use_fixture: boolean;
  model: "auto" | SessionModel;
  models: SessionModel[];
  auto: boolean;
  costs: { spread_price: number; slippage_price: number; fee_per_fill_usd: number };
  sizing: { mode: "fixed_units" | "fixed_risk"; units: number; risk_usd: number };
  execution: { mode: "next_open" | "signal_close"; target_anchor: "entry" | "signal_close" };
  target_r: number;
}

export function createRun(input: RunInput, signal?: AbortSignal): Promise<SessionRunResponse> {
  return requestJson<SessionRunResponse>("/research/runs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
    signal,
  });
}

export function listResearchDatasets(signal?: AbortSignal): Promise<DatasetSummary[]> {
  return requestJson<DatasetSummary[]>("/research/datasets", { signal });
}

export interface ImportInput {
  dataset_id: string;
  filename: string;
  instrument_id: string;
  timeframe: string;
  acknowledge_naive_utc: boolean;
  content: string;
}

export function previewDataset(input: Omit<ImportInput, "dataset_id">, signal?: AbortSignal) {
  return requestJson<{
    filename: string;
    checksum: string;
    rows: number;
    timeframe: string;
    instrument_id: string;
    first_ts: string;
    last_ts: string;
    validation: ValidationReport;
    spec: DatasetSpec;
  }>("/research/datasets/preview", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
    signal,
  });
}

export function importDataset(input: ImportInput, signal?: AbortSignal): Promise<ImportResult> {
  return requestJson<ImportResult>("/research/datasets", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
    signal,
  });
}

export function getSessionRun(runId: string, signal?: AbortSignal): Promise<SessionRunDetail> {
  return requestJson<SessionRunDetail>(`/research/runs/${encodeURIComponent(runId)}`, { signal });
}

export function researchExportUrl(runId: string, kind: "export" | "csv"): string {
  const path = `/research/runs/${encodeURIComponent(runId)}/${kind === "csv" ? "trades?format=csv" : "export"}`;
  return `${API_BASE}${path}`;
}

export interface SessionWindowInfo {
  name: string;
  timezone: string;
  start_local: string;
  end_local: string;
  duration_minutes: number;
  display_timezone: string;
  display_example: string;
  note: string;
}

/** Session windows in exchange-local and operator display time. */
export function listSessionWindows(
  reference: string,
  signal?: AbortSignal,
): Promise<SessionWindowInfo[]> {
  return requestJson(`/research/sessions?reference=${encodeURIComponent(reference)}`, { signal });
}

export interface TargetSelectionRow {
  model: string;
  target_r: number;
  selected: boolean;
  reason: string;
  training_trades: number;
  discarded_boundary: number;
  min_training_trades: number;
  note: string;
  candidates: {
    target_r: number;
    trades: number;
    wins: number;
    net_pnl: number;
    gross_pnl: number;
    win_rate: number;
  }[];
}

/** Compare 1R/1.5R/2R/2.5R per model. In-sample; nothing is persisted. */
export function selectTargets(
  input: {
    instrument_id: string;
    dataset_id: string | null;
    use_fixture: boolean;
    costs: { spread_price: number; slippage_price: number; fee_per_fill_usd: number };
    training_end: string | null;
  },
  signal?: AbortSignal,
): Promise<{ training_end: string | null; models: TargetSelectionRow[] }> {
  return requestJson("/research/target-selection", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
    signal,
  });
}
