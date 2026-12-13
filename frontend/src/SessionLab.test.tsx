import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import App from "./App";
import type { SessionReport, SessionRunDetail } from "./types";

const fetchMock = vi.fn();
const response = (body: unknown, status = 200) => ({
  ok: status >= 200 && status < 300,
  status,
  statusText: "Error",
  json: async () => body,
});

const report: SessionReport = {
  instrument_id: "XAUUSD",
  model: "auto",
  status: "completed",
  execution_mode: "next_open",
  trade_count: 10,
  gross_pnl: 3.87716,
  total_costs: 5.0,
  net_pnl: -1.12284,
  win_rate: 0.7,
  profit_factor: 1.5,
  expectancy_r: 0.274591,
  max_closed_drawdown: 3.34901,
  max_intrabar_drawdown: 3.24082,
  coverage: 10 / 54,
  cost_breakdown: { spread: 3.0, slippage: 1.0, fees: 1.0 },
  by_model: {
    opening_break: { trades: 4, wins: 3, net_pnl: 1.66543, gross_pnl: 3.5, win_rate: 0.75, expectancy_r: 0.4 },
    sweep_reclaim: { trades: 6, wins: 4, net_pnl: -2.78827, gross_pnl: 0.37716, win_rate: 0.6667, expectancy_r: 0.2 },
  },
  sessions: {
    eligible: 54, traded: 10, skipped: 44, invalid: 0, coverage: 10 / 54,
    by_name: {
      London: { eligible: 27, traded: 7, skipped: 20, invalid: 0, coverage: 7 / 27 },
      NewYork: { eligible: 27, traded: 3, skipped: 24, invalid: 0, coverage: 3 / 27 },
    },
  },
  equity_curve: [],
};

const detail: SessionRunDetail = {
  run_id: "run.demo",
  manifest: {
    run_id: "run.demo",
    config_hash: "abc",
    created_at: "2026-12-13T10:00:00Z",
    manifest: {
      instrument_id: "XAUUSD", timeframe: "5m", model: "auto",
      strategy: "strat.session.m5", strategy_version: "1.0.0",
      dataset: {
        dataset_id: "ds.api", source: "csv", source_checksum: "da19ad99ad1bd73d8600ca43", rows: 4536,
        is_fixture: true, spec: null,
      },
      costs: { spread_price: 0.3, slippage_price: 0.05, slippage_bps: 0, fee_per_fill_usd: 0.05 },
      sizing: {}, execution: {},
      evaluation: { start: "2026-01-05T07:00:00Z", end: "2026-02-10T21:00:00Z" },
    },
  },
  report: { run_id: "run.demo", status: "completed", created_at: "2026-12-13T10:00:00Z", report },
  trades: [
    {
      trade_index: 1, instrument_id: "XAUUSD", model: "opening_break", side: "long",
      session_name: "London", session_date: "2026-01-07",
      signal_time: "2026-01-07T08:15:00Z", entry_time: "2026-01-07T08:20:00Z", exit_time: "2026-01-07T08:25:00Z",
      entry_price: 2400.43, exit_price: 2401.15, stop_price: 2399.95, target_price: 2401.15,
      quantity: 1, multiplier: 1, gross_pnl: 0.72, spread_cost: 0.3, slippage_cost: 0.1, fees: 0.1,
      net_pnl: 0.22, planned_risk: 0.48, realised_risk: 1.18, net_r: 0.875,
      exit_reason: "target", flags: [],
    },
  ],
  sessions: [],
};

beforeEach(() => {
  window.history.replaceState({}, "", "/session-lab");
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function mockLab({ datasets = [{ dataset_id: "ds.api", symbol: "XAUUSD", timeframe: "5m", source: "csv", rows: 4536, first_ts: null, last_ts: null, checksum: null }] } = {}) {
  fetchMock.mockImplementation((url: string, options?: RequestInit) => {
    if (url === "/api/v1/research/datasets") return Promise.resolve(response(datasets));
    if (url === "/api/v1/research/runs" && options?.method === "POST") {
      return Promise.resolve(response({
        run_id: "run.demo", status: "completed", bars: 4536, trades: 10, report, manifest: detail.manifest.manifest,
      }, 201));
    }
    if (url === "/api/v1/research/runs/run.demo") return Promise.resolve(response(detail));
    if (String(url).startsWith("/api/v1/research/sessions")) return Promise.resolve(response(sessionCalendar));
    throw new Error(`Unexpected request ${url}`);
  });
}

const sessionCalendar = [
  {
    name: "London", timezone: "Europe/London", start_local: "08:00", end_local: "16:30",
    duration_minutes: 510, display_timezone: "Africa/Johannesburg",
    display_example: "10:00–18:30", note: "",
  },
  {
    name: "NewYork", timezone: "America/New_York", start_local: "09:30", end_local: "16:00",
    duration_minutes: 390, display_timezone: "Africa/Johannesburg",
    display_example: "16:30–23:00", note: "",
  },
];

describe("session lab", () => {
  it("shows the experiment form and why targets are entry-anchored", async () => {
    mockLab();
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Session lab" })).not.toBeNull();
    expect(screen.getByText(/Targets are measured from the executed entry/)).not.toBeNull();
    expect(await screen.findByText(/LOOPBACK ONLY/)).not.toBeNull();
    expect(screen.getByRole("button", { name: /Run experiment/ })).not.toBeNull();
  });

  it("loads imported datasets into the picker", async () => {
    mockLab();
    render(<App />);
    expect(await screen.findByRole("option", { name: /ds\.api · XAUUSD · 4536 rows/ })).not.toBeNull();
  });

  it("runs an experiment and renders the persisted report", async () => {
    mockLab();
    render(<App />);
    await screen.findByRole("option", { name: /ds\.api/ });
    fireEvent.click(screen.getByRole("button", { name: /Run experiment/ }));

    // The id and the sentence are separate nodes, so match on the sentence itself.
    expect(await screen.findByText(/persisted\. Results below\./)).not.toBeNull();
    expect(screen.getAllByText("run.demo").length).toBeGreaterThan(0);
    expect(await screen.findByText("Fixture data.")).not.toBeNull();
    // signed() renders a true minus sign (U+2212), not an ASCII hyphen.
    expect(screen.getAllByText("−1.12").length).toBeGreaterThan(0);
    expect(screen.getByText("70.0%")).not.toBeNull();
    expect(screen.getByText("18.5%")).not.toBeNull();
    expect(screen.getByText("Opening break")).not.toBeNull();
    // "London" now appears both in the calendar chips and the session table.
    expect(screen.getAllByText("London").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("TRADE LEDGER · 1 TRADES")).not.toBeNull();

    const call = fetchMock.mock.calls.find(([url]) => url === "/api/v1/research/runs");
    const body = JSON.parse(String(call?.[1]?.body));
    expect(body.execution.target_anchor).toBe("entry");
    expect(body.dataset_id).toBe("ds.api");
  });

  it("downloads the trade ledger and the full export", async () => {
    mockLab();
    render(<App />);
    await screen.findByRole("option", { name: /ds\.api/ });
    fireEvent.click(screen.getByRole("button", { name: /Run experiment/ }));
    await screen.findByText(/persisted\. Results below\./);

    const csv = await screen.findByRole("link", { name: /Trades CSV/ });
    expect(csv.getAttribute("href")).toBe("/api/v1/research/runs/run.demo/trades?format=csv");
    const zip = screen.getByRole("link", { name: /Full export/ });
    expect(zip.getAttribute("href")).toBe("/api/v1/research/runs/run.demo/export");
  });

  it("warns that the fixture is not a performance result", async () => {
    mockLab();
    render(<App />);
    fireEvent.click(await screen.findByRole("checkbox", { name: /labelled offline fixture/i }));
    expect(await screen.findByText(/not a\s+performance result/i)).not.toBeNull();
  });

  it("surfaces a backend error instead of inventing a result", async () => {
    fetchMock.mockImplementation((url: string) => {
      if (url === "/api/v1/research/datasets") return Promise.resolve(response([]));
      if (String(url).startsWith("/api/v1/research/sessions")) return Promise.resolve(response([]));
      if (url === "/api/v1/research/runs") {
        return Promise.resolve(response({ detail: "dataset_id is required unless use_fixture is true" }, 422));
      }
      throw new Error(`Unexpected request ${url}`);
    });
    render(<App />);
    await screen.findByText(/No datasets imported yet/);
    fireEvent.click(screen.getByRole("checkbox", { name: /labelled offline fixture/i }));
    fireEvent.click(screen.getByRole("button", { name: /Run experiment/ }));
    expect(await screen.findByText(/dataset_id is required/)).not.toBeNull();
    expect(screen.queryByText("Fixture data.")).toBeNull();
  });

  it("opens a run from the URL and shows provenance", async () => {
    window.history.replaceState({}, "", "/session-lab?run=run.demo");
    mockLab();
    render(<App />);
    expect(await screen.findByText(/PROVENANCE · run\.demo/)).not.toBeNull();
    expect(screen.getByText("ds.api")).not.toBeNull();
    expect(screen.getByText("4536")).not.toBeNull();
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/research/runs/run.demo", expect.objectContaining({ signal: expect.any(AbortSignal) }),
    ));
  });

  it("keeps auto priority honest: warns when only the first model will run", async () => {
    mockLab();
    render(<App />);
    await screen.findByRole("option", { name: /ds\.api/ });
    fireEvent.click(screen.getByRole("checkbox", { name: /Auto priority/ }));
    expect(await screen.findByText(/only Opening break runs/)).not.toBeNull();
  });
});

describe("target study", () => {
  const study = {
    training_end: "2026-01-20T00:00:00Z",
    models: [{
      model: "opening_break", target_r: 1.5, selected: false, reason: "insufficient_samples",
      training_trades: 2, discarded_boundary: 0, min_training_trades: 30, note: "in-sample",
      candidates: [
        { target_r: 1.0, trades: 2, wins: 2, net_pnl: 0.35, gross_pnl: 1.0, win_rate: 1.0 },
        { target_r: 1.5, trades: 2, wins: 2, net_pnl: 0.83, gross_pnl: 1.4, win_rate: 1.0 },
        { target_r: 2.0, trades: 2, wins: 2, net_pnl: 1.31, gross_pnl: 1.9, win_rate: 1.0 },
        { target_r: 2.5, trades: 2, wins: 2, net_pnl: 1.31, gross_pnl: 1.9, win_rate: 1.0 },
      ],
    }],
  };

  it("compares multiples and shows why it fell back", async () => {
    fetchMock.mockImplementation((url: string) => {
      if (url === "/api/v1/research/datasets") {
        return Promise.resolve(response([{
          dataset_id: "ds.api", symbol: "XAUUSD", timeframe: "5m", source: "csv", rows: 4536,
          first_ts: null, last_ts: null, checksum: null,
        }]));
      }
      if (String(url).startsWith("/api/v1/research/sessions")) return Promise.resolve(response([]));
      if (url === "/api/v1/research/target-selection") return Promise.resolve(response(study));
      throw new Error(`Unexpected request ${url}`);
    });
    render(<App />);
    await screen.findByRole("option", { name: /ds\.api/ });
    fireEvent.click(screen.getByRole("button", { name: /Compare targets/ }));

    expect(await screen.findByText(/fallback \(Insufficient samples\)/i)).not.toBeNull();
    expect(screen.getByText(/2 training trades/)).not.toBeNull();
    expect(screen.getAllByText("1R").length).toBeGreaterThan(0);
    expect(screen.getAllByText("2.5R").length).toBeGreaterThan(0);
  });

  it("sends a UTC instant, never a naive local time", async () => {
    fetchMock.mockImplementation((url: string, options?: RequestInit) => {
      if (url === "/api/v1/research/datasets") {
        return Promise.resolve(response([{
          dataset_id: "ds.api", symbol: "XAUUSD", timeframe: "5m", source: "csv", rows: 4536,
          first_ts: null, last_ts: null, checksum: null,
        }]));
      }
      if (String(url).startsWith("/api/v1/research/sessions")) return Promise.resolve(response([]));
      if (url === "/api/v1/research/target-selection") return Promise.resolve(response(study));
      throw new Error(`Unexpected request ${url} ${options?.method ?? ""}`);
    });
    render(<App />);
    await screen.findByRole("option", { name: /ds\.api/ });
    fireEvent.click(screen.getByRole("button", { name: /Compare targets/ }));
    await screen.findByText(/training trades/);

    const call = fetchMock.mock.calls.find(([url]) => url === "/api/v1/research/target-selection");
    const body = JSON.parse(String(call?.[1]?.body));
    expect(body.training_end).toMatch(/\+00:00$/);
  });
});

describe("session calendar", () => {
  it("shows exchange-local windows next to Johannesburg time", async () => {
    mockLab();
    render(<App />);
    // Rendered as "08:00–16:30 local · 10:00–18:30 Johannesburg"; JSX splits it
    // across text nodes, so assert on the container's text.
    await waitFor(() => expect(document.querySelector(".session-calendar")).not.toBeNull());
    const text = document.querySelector(".session-calendar")?.textContent ?? "";
    expect(text).toContain("08:00–16:30");
    expect(text).toContain("10:00–18:30");
    expect(text).toContain("16:30–23:00");
    expect(text).toContain("moves with DST");
  });

  it("still runs when the calendar endpoint fails", async () => {
    fetchMock.mockImplementation((url: string, options?: RequestInit) => {
      if (url === "/api/v1/research/datasets") {
        return Promise.resolve(response([{
          dataset_id: "ds.api", symbol: "XAUUSD", timeframe: "5m", source: "csv", rows: 4536,
          first_ts: null, last_ts: null, checksum: null,
        }]));
      }
      if (String(url).startsWith("/api/v1/research/sessions")) {
        return Promise.resolve(response({ detail: "unavailable" }, 503));
      }
      if (url === "/api/v1/research/runs" && options?.method === "POST") {
        return Promise.resolve(response({
          run_id: "run.demo", status: "completed", bars: 4536, trades: 10,
          report, manifest: detail.manifest.manifest,
        }, 201));
      }
      if (url === "/api/v1/research/runs/run.demo") return Promise.resolve(response(detail));
      throw new Error(`Unexpected request ${url}`);
    });
    render(<App />);
    await screen.findByRole("option", { name: /ds\.api/ });
    fireEvent.click(screen.getByRole("button", { name: /Run experiment/ }));
    expect(await screen.findByText(/persisted\. Results below\./)).not.toBeNull();
  });
});
