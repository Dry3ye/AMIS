import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import App from "./App";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("starts a paper test with explicit costs and a supported dataset", async () => {
  window.history.pushState({}, "", "/forward");
  const post = vi.fn();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      let data: unknown = [];
      if (url.endsWith("/datasets"))
        data = [
          { symbol: "XAUUSD", timeframe: "5m", dataset_id: "gold" },
          { symbol: "US30", timeframe: "1m", dataset_id: "minute" },
        ];
      if (url.endsWith("/rules"))
        data = [{ rule_id: "studio.0011223344556677", label: "Alpha" }];
      if (init?.method === "POST") post(JSON.parse(String(init.body)));
      return new Response(JSON.stringify(data));
    }),
  );
  render(<App />);
  await screen.findByText(/XAUUSD · gold/);
  expect(screen.queryByText(/US30 · minute/)).toBeNull();
  fireEvent.change(screen.getByLabelText("Studio rule"), {
    target: { value: "studio.0011223344556677" },
  });
  fireEvent.change(screen.getByLabelText("M5 history"), {
    target: { value: "gold" },
  });
  fireEvent.click(screen.getByText("Start paper test"));
  expect(post).toHaveBeenCalledWith({
    rule_id: "studio.0011223344556677",
    dataset_id: "gold",
    provider: "csv",
    spread_price: 0.3,
    slippage_price: 0.05,
    fee_per_fill_usd: 0.05,
    folds: 3,
  });
  await screen.findByText("Start paper test");
});

it("shows risk estimates separately from actual paper results", async () => {
  const { PaperReview } = await import("./pages/PaperReview");
  render(
    <PaperReview
      result={{
        stage: "retired",
        reason: "Two losing blocks",
        checked: 50,
        passing: 2,
        windows: 2,
        history_ok: true,
        metrics: {
          sample: 50,
          paths: 500,
          loss_fraction: 0.22,
          net: 23,
          previous: -3,
          recent: -2,
          double_cost_net: 10,
          without_best: 11,
          p05_net: -4,
          p95_drawdown: 89,
        },
        events: [
          {
            closed: 50,
            before: "watch",
            after: "retired",
            reason: "Losses",
            at: "2026-01-01",
          },
        ],
      }}
    />,
  );
  expect(screen.getByText(/22.0% of 500/)).toBeTruthy();
  expect(screen.getByText(/watch → retired/)).toBeTruthy();
  expect(screen.getByText(/permanent/)).toBeTruthy();
});
