import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import App from "./App";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
it("pastes Pine, searches real history and exposes the complete source export", async () => {
  window.history.pushState({}, "", "/pine");
  const source = '//@version=6\nstrategy("My strategy")\nrr = input.float(2.0)';
  const metrics = { trade_count: 0, net_pnl: 0, max_close_drawdown: 0, rejected_orders: 0, open_position: null, trades: [] };
  let researchBody: Record<string, unknown> | undefined;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    let data: unknown = [];
    if (url.endsWith("/research/datasets")) data = [{ dataset_id: "real", symbol: "XAUUSD", timeframe: "5m" }];
    if (url.endsWith("/pine/inspect")) data = { inputs: [{ name: "rr", kind: "float", default: 2, minval: .5 }] };
    if (url.endsWith("/pine/research")) {
      researchBody = JSON.parse(String(init.body));
      data = { run_id: "pine.test", status: "no_improvement_found", split: { training_bars: 500, later_bars: 200, later_start: "2025-01-10" }, baseline_training: metrics, baseline_later: metrics, selected_later: metrics, selected_overrides: {}, exported_source: source, candidates: [], warnings: [] };
    }
    return { ok: true, json: async () => data };
  }));
  render(<App />);
  await screen.findByRole("option", { name: "real" });
  fireEvent.change(screen.getByLabelText("Pine source"), { target: { value: source } });
  fireEvent.click(screen.getByRole("button", { name: "Inspect script" }));
  await screen.findByText(/Parsed successfully/);
  fireEvent.change(screen.getByLabelText("Dataset"), { target: { value: "real" } });
  fireEvent.click(screen.getByRole("button", { name: "Backtest and improve inputs" }));
  await screen.findByText(/No qualifying improvement found/);
  expect(researchBody?.source).toBe(source);
  expect(researchBody?.dataset_id).toBe("real");
  expect(researchBody?.search).toEqual({ rr: [1.6, 2, 2.4] });
  expect((screen.getByLabelText("Complete exported Pine v6") as HTMLTextAreaElement).value).toBe(source);
  expect(screen.getByRole("button", { name: "Download .pine" })).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Pine source"), { target: { value: source + "\n// changed" } });
  expect(screen.queryByRole("button", { name: "Backtest and improve inputs" })).toBeNull();
});
