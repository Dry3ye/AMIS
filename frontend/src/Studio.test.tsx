import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import App from "./App";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("registers a rule and runs each candidate against the selected M5 dataset", async () => {
  window.history.pushState({}, "", "/studio");
  const ids = ["a", "b", "c", "d", "e"];
  let definitions: unknown[] = [];
  const trials: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      let data: unknown = [];
      if (url.endsWith("/ideas/options"))
        data = { providers: [], links: false, audio: false };
      if (url.endsWith("/datasets"))
        data = [{ dataset_id: "gold", symbol: "XAUUSD", timeframe: "5m" }];
      if (url.endsWith("/rules")) {
        if (init.method === "POST") {
          const body = JSON.parse(String(init.body));
          expect(body.generation).toBe(0);
          expect(body.rule.session).toBe("London");
          definitions = ids.map((rule_id) => ({
            label: rule_id,
            rule_id,
            definition: body.rule,
          }));
          data = ids;
        } else data = definitions;
      }
      if (url.endsWith("/trial")) {
        const body = JSON.parse(String(init.body));
        expect(body.dataset_id).toBe("gold");
        trials.push(body.rule_id);
        data = {
          model: body.rule_id,
          run_id: "run." + body.rule_id,
          trade_count: 0,
          net_pnl: 0,
          expectancy_r: null,
          max_closed_drawdown: null,
          coverage: 0,
          verdict: "insufficient",
        };
      }
      return { ok: true, json: async () => data };
    }),
  );
  render(<App />);
  await screen.findByRole("option", { name: /XAUUSD · gold/ });
  fireEvent.change(screen.getByLabelText("Market history"), {
    target: { value: "gold" },
  });
  fireEvent.change(screen.getByLabelText("Session"), {
    target: { value: "London" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Discover and compare" }));
  await screen.findByText("Complete · 5 of 5", {}, { timeout: 5000 });
  expect(trials).toEqual(ids);
  expect(screen.getByRole("link", { name: /run.e/ }).getAttribute("href")).toBe(
    "/session-lab?run=run.e",
  );
});
