import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import App from "./App";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("starts a discovery job with the selected data and displays failed screens", async () => {
  window.history.pushState({}, "", "/discovery");
  let plan: Record<string, unknown> | null = null;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      let data: unknown = [];
      if (url.endsWith("/datasets"))
        data = [
          {
            dataset_id: "gold",
            symbol: "XAUUSD",
            rows: 70000,
            timeframe: "5m",
          },
        ];
      if (url.endsWith("/discovery")) {
        if (init.method === "POST") {
          plan = JSON.parse(String(init.body));
          data = { id: "c1" };
        } else if (plan)
          data = [{ id: "c1", status: "completed", name: "Gold" }];
      }
      if (url.endsWith("/discovery/c1"))
        data = {
          job_id: "c1",
          status: "completed",
          processed: 4,
          total: 6,
          progress: 1,
          result: { outcome: "No candidate qualified" },
          inputs: {
            context: { instrument: "XAUUSD" },
            plan,
            cut: "2025-09-01",
            train_bars: 49000,
            later_bars: 21000,
          },
          rows: [
            {
              rule_id: "k1",
              rule: { trigger: "momentum", lookback: 6, threshold: 1 },
              stage: "train",
              trades: 10,
              index: 1,
              run_id: "run.a",
              reason: "insufficient",
            },
          ],
        };
      return { ok: true, json: async () => data };
    }),
  );
  render(<App />);
  await screen.findByRole("option", { name: "XAUUSD · gold" });
  fireEvent.change(screen.getByLabelText("Dataset"), {
    target: { value: "gold" },
  });
  fireEvent.click(screen.getByLabelText(/Explore context filters/));
  fireEvent.click(screen.getByRole("button", { name: "Start discovery" }));
  expect(await screen.findByText("Small sample")).toBeTruthy();
  expect(plan).toMatchObject({
    coverage: 0.8,
    explore_context: true,
    dataset_id: "gold",
    seed_rule: null,
  });
  expect(screen.getByText(/No candidate qualified/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Use as seed" }));
  expect(
    (screen.getByLabelText("Starting rule") as HTMLSelectElement).value,
  ).toBe("k1");
});
