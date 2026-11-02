import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import App from "./App";
import type { JournalEntry, Run } from "./types";

const fetchMock = vi.fn();
const response = (body: unknown, status = 200) => ({
  ok: status >= 200 && status < 300,
  status,
  statusText: status === 422 ? "Unprocessable Entity" : "Error",
  json: async () => body,
});
const health = {
  status: "ok", version: "0.1.0",
  checks: {
    database: { status: "ready" }, migrations: { status: "ready", applied: [1, 2, 3] },
    lm_studio: { status: "unavailable", model: "local-model", required: false },
  },
};
const run: Run = {
  run_id: "run.latest", run_type: "backtest", strategy: "strat.statarb.pairs", status: "completed",
  started_at: "2026-10-31T12:00:00Z", finished_at: "2026-10-31T12:01:00Z", metadata: { fills: 12 },
};
const journalBase: JournalEntry = {
  entry_id: "summary.latest", entry_type: "run_summary", run_id: run.run_id, strategy: run.strategy,
  symbol: null, side: null, pnl: null, total_trades: 6, total_pnl: 101.45, expectancy: 16.9,
  win_rate: 1 / 6, profit_factor: 2.23, sharpe: 0.21, max_drawdown: 82.17,
  created_at: "2026-10-31T12:01:00Z",
};
const trade: JournalEntry = {
  ...journalBase, entry_id: "trade.1", entry_type: "trade_review", symbol: "XAUUSD", side: "sell", pnl: 183.62,
};
const previousSummary: JournalEntry = {
  ...journalBase, entry_id: "summary.previous", run_id: "run.previous", total_pnl: -10,
  created_at: "2026-10-30T12:01:00Z",
};

function mockDashboard({ runs = [run], entries = [journalBase, trade, previousSummary], readiness = health } = {}) {
  fetchMock.mockImplementation((url: string) => {
    if (url === "/api/v1/health") return Promise.resolve(response(readiness));
    if (url === "/api/v1/runs?limit=100") return Promise.resolve(response(runs));
    if (url === "/api/v1/journal/recent?limit=200") return Promise.resolve(response(entries));
    throw new Error(`Unexpected request ${url}`);
  });
}

beforeEach(() => {
  window.history.replaceState({}, "", "/");
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("research dashboard", () => {
  it("shows recorded metrics, charts and status from the API", async () => {
    mockDashboard();
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Research overview" })).not.toBeNull();
    expect(await screen.findByRole("img", { name: "Net P&L for 2 journalled runs, oldest to newest" })).not.toBeNull();
    expect(screen.getAllByText("+101.45").length).toBeGreaterThan(0);
    expect(screen.getAllByText("16.7%").length).toBeGreaterThan(0);
    expect(screen.getByRole("img", { name: "Win rate 16.7% from 6 trades" })).not.toBeNull();
    expect(screen.getByText("Winning trades")).not.toBeNull();
    expect(screen.getByText("Other trades")).not.toBeNull();
    expect(screen.getByRole("img", { name: "P&L for 1 recent journal entry" })).not.toBeNull();
    expect(screen.getByText("LM Studio")).not.toBeNull();
    expect(screen.getByText("unavailable")).not.toBeNull();
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/health", expect.objectContaining({ signal: expect.any(AbortSignal) }));
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/runs?limit=100", expect.objectContaining({ signal: expect.any(AbortSignal) }));
  });

  it("shows honest empty states instead of invented results", async () => {
    mockDashboard({ runs: [], entries: [] });
    render(<App />);
    expect(await screen.findByText("Your research starts here")).not.toBeNull();
    expect(screen.getByText("No runs recorded")).not.toBeNull();
    expect(screen.getAllByText("No trade data yet").length).toBeGreaterThan(0);
    expect(screen.queryByRole("img", { name: /Net P&L for/ })).toBeNull();
  });

  it("does not present a win rate for a run without trades", async () => {
    mockDashboard({ entries: [{ ...journalBase, total_trades: 0, win_rate: 0 }] });
    render(<App />);
    await screen.findByText("No trade data yet");
    expect(screen.queryByText("0.0%")).toBeNull();
  });

  it("shows an unavailable readiness report even when health returns 503", async () => {
    fetchMock.mockImplementation((url: string) => {
      if (url === "/api/v1/health") return Promise.resolve(response({
        ...health, status: "unavailable", checks: { ...health.checks, database: { status: "unavailable" } },
      }, 503));
      if (url === "/api/v1/runs?limit=100" || url === "/api/v1/journal/recent?limit=200") return Promise.resolve(response([]));
      throw new Error(`Unexpected request ${url}`);
    });
    render(<App />);
    const panel = (await screen.findByRole("heading", { name: "System health" })).closest("section")!;
    await waitFor(() => expect(within(panel).getAllByText("unavailable").length).toBeGreaterThanOrEqual(2));
  });

  it("reports a health network failure without hiding available run data", async () => {
    fetchMock.mockImplementation((url: string) => {
      if (url === "/api/v1/health") return Promise.reject(new Error("offline"));
      if (url === "/api/v1/runs?limit=100") return Promise.resolve(response([run]));
      if (url === "/api/v1/journal/recent?limit=200") return Promise.resolve(response([journalBase]));
      throw new Error(`Unexpected request ${url}`);
    });
    render(<App />);
    expect(await screen.findByText(/Could not load system health/)).not.toBeNull();
    expect(await screen.findByRole("link", { name: "run.latest" })).not.toBeNull();
    expect(screen.getAllByText("+101.45").length).toBeGreaterThan(0);
  });

  it("refreshes all data and navigates to the backtest page", async () => {
    mockDashboard();
    render(<App />);
    await screen.findByRole("link", { name: "run.latest" });
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(6));
    fireEvent.click(screen.getByRole("link", { name: "Backtest" }));
    expect(screen.getByRole("heading", { name: "Run Backtest" })).not.toBeNull();
  });

  it("times out stalled dashboard requests and allows a retry", () => {
    vi.useFakeTimers();
    try {
      fetchMock.mockImplementation(() => new Promise(() => {}));
      render(<App />);
      act(() => { vi.advanceTimersByTime(15_000); });
      expect(screen.getByText(/Could not load system health/)).not.toBeNull();
      expect(screen.getByText(/Could not load recent runs/)).not.toBeNull();
      expect(screen.getAllByText(/Could not load journal results/).length).toBeGreaterThan(0);
      fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
      expect(fetchMock).toHaveBeenCalledTimes(6);
    } finally {
      vi.useRealTimers();
    }
  });

  it("aborts all outstanding overview requests when leaving the page", () => {
    const signals: AbortSignal[] = [];
    fetchMock.mockImplementation((_url: string, options: { signal: AbortSignal }) => {
      signals.push(options.signal);
      return new Promise(() => {});
    });
    render(<App />);
    fireEvent.click(screen.getByRole("link", { name: "Backtest" }));
    expect(signals).toHaveLength(3);
    expect(signals.every((signal) => signal.aborted)).toBe(true);
  });

  it("offers a way home for unknown routes", () => {
    window.history.replaceState({}, "", "/not-a-page");
    render(<App />);
    expect(screen.getByRole("heading", { name: "Page not found" })).not.toBeNull();
    expect(screen.getByRole("link", { name: "Back to overview" })).not.toBeNull();
  });

  it("does not advertise the removed WebSocket endpoint", () => {
    window.history.replaceState({}, "", "/settings");
    render(<App />);
    expect(screen.getByText("/api/v1/runs/{run_id}")).not.toBeNull();
    expect(screen.queryByText(/ws:\/\/localhost/)).toBeNull();
  });
});

describe("backtest requests", () => {
  beforeEach(() => window.history.replaceState({}, "", "/backtest"));

  it("runs a backtest and displays the persisted run", async () => {
    fetchMock.mockResolvedValueOnce(response({ run_id: "run.test", bars: 390, fills: 12, metrics: { total_pnl: 101.45 } }, 201));
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Run Backtest" }));
    expect(await screen.findByText("Run ID: run.test")).not.toBeNull();
    expect(screen.getByText("+101.45")).not.toBeNull();
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/backtest", expect.objectContaining({
      method: "POST", body: JSON.stringify({ strategy: "strat.statarb.pairs", seed: 42, n_flat: 180 }),
    }));
  });

  it("shows the server's problem detail and allows retry", async () => {
    fetchMock.mockResolvedValueOnce(response({ detail: "Invalid configuration" }, 422));
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Run Backtest" }));
    expect(await screen.findByText("Invalid configuration")).not.toBeNull();
    expect((screen.getByRole("button", { name: "Run Backtest" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("shows structured validation details from the server", async () => {
    fetchMock.mockResolvedValueOnce(response({ detail: [{ loc: ["body", "n_flat"], msg: "Value is too large" }] }, 422));
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Run Backtest" }));
    expect(await screen.findByText("n_flat: Value is too large")).not.toBeNull();
  });

  it("shows a useful network error and permits retrying", async () => {
    fetchMock.mockRejectedValueOnce(new Error("offline"));
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Run Backtest" }));
    expect(await screen.findByText(/Could not reach the API/)).not.toBeNull();
    expect((screen.getByRole("button", { name: "Run Backtest" }) as HTMLButtonElement).disabled).toBe(false);
  });
});

describe("research workflows", () => {
  it("opens run details from a deep link and shows recorded events", async () => {
    window.history.replaceState({}, "", "/runs?run=run.latest");
    fetchMock.mockImplementation((url: string) => {
      if (url === "/api/v1/runs?limit=100") return Promise.resolve(response([run]));
      if (url === "/api/v1/runs/run.latest") return Promise.resolve(response({
        ...run, dataset_id: null, events: [{ event_id: "evt.1", event_type: "market.bar", aggregate_id: "XAUUSD", occurred_at: "2020-01-01T00:00:00Z", payload: { close: 181 } }],
      }));
      throw new Error(`Unexpected request ${url}`);
    });
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Recorded events" })).not.toBeNull();
    expect(screen.getByText("market.bar")).not.toBeNull();
    expect(screen.getByText("Not recorded")).not.toBeNull();
    expect(screen.getByText(/simulation clock/)).not.toBeNull();
  });

  it("registers a dataset and displays the API response", async () => {
    window.history.replaceState({}, "", "/datasets");
    const dataset = { dataset_id: "ds.gold", symbol: "XAUUSD", timeframe: "1h", source: "csv", rows: 25, registered_at: "2026-10-31T12:00:00Z" };
    let registered = false;
    fetchMock.mockImplementation((url: string, options?: RequestInit) => {
      if (url === "/api/v1/datasets" && options?.method === "POST") {
        registered = true;
        return Promise.resolve(response(dataset, 201));
      }
      if (url === "/api/v1/datasets") return Promise.resolve(response(registered ? [dataset] : []));
      throw new Error(`Unexpected request ${url}`);
    });
    render(<App />);
    await screen.findByText("No datasets registered");
    fireEvent.change(screen.getByLabelText("DATASET ID"), { target: { value: "ds.gold" } });
    fireEvent.change(screen.getByLabelText("SYMBOL"), { target: { value: "XAUUSD" } });
    fireEvent.change(screen.getByLabelText("TIMEFRAME"), { target: { value: "1h" } });
    fireEvent.change(screen.getByLabelText("SOURCE"), { target: { value: "csv" } });
    fireEvent.change(screen.getByLabelText("ROWS"), { target: { value: "25" } });
    fireEvent.click(screen.getByRole("button", { name: "Register dataset" }));
    expect(await screen.findByRole("status")).not.toBeNull();
    expect(await screen.findByText("ds.gold")).not.toBeNull();
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/datasets", expect.objectContaining({
      method: "POST", body: JSON.stringify({ dataset_id: "ds.gold", symbol: "XAUUSD", timeframe: "1h", source: "csv", rows: 25 }),
    }));
  });

  it("keeps the dataset form usable after a duplicate-id conflict", async () => {
    window.history.replaceState({}, "", "/datasets");
    fetchMock.mockImplementation((url: string, options?: RequestInit) => {
      if (url === "/api/v1/datasets" && options?.method === "POST") return Promise.resolve(response({ detail: "Dataset already exists" }, 409));
      if (url === "/api/v1/datasets") return Promise.resolve(response([]));
      throw new Error(`Unexpected request ${url}`);
    });
    render(<App />);
    await screen.findByText("No datasets registered");
    fireEvent.change(screen.getByLabelText("DATASET ID"), { target: { value: "duplicate" } });
    fireEvent.change(screen.getByLabelText("SYMBOL"), { target: { value: "XAUUSD" } });
    fireEvent.change(screen.getByLabelText("TIMEFRAME"), { target: { value: "1h" } });
    fireEvent.change(screen.getByLabelText("SOURCE"), { target: { value: "csv" } });
    fireEvent.click(screen.getByRole("button", { name: "Register dataset" }));
    expect(await screen.findByText("Dataset already exists")).not.toBeNull();
    expect((screen.getByRole("button", { name: "Register dataset" }) as HTMLButtonElement).disabled).toBe(false);
    expect((screen.getByLabelText("DATASET ID") as HTMLInputElement).value).toBe("duplicate");
  });

  it("loads journal entries for a selected run", async () => {
    window.history.replaceState({}, "", "/journal?run=run.latest");
    fetchMock.mockImplementation((url: string) => {
      if (url === "/api/v1/runs?limit=100") return Promise.resolve(response([run]));
      if (url === "/api/v1/journal/run/run.latest") return Promise.resolve(response([trade]));
      throw new Error(`Unexpected request ${url}`);
    });
    render(<App />);
    expect(await screen.findByText("XAUUSD")).not.toBeNull();
    expect(screen.getByText("+183.62")).not.toBeNull();
    expect(screen.getByLabelText("FILTER BY RUN")).not.toBeNull();
  });
});
