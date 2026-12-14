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
