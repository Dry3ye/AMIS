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

it("loads a sequence without submitting and returns to the original v1 shape", async () => {
  window.history.pushState({}, "", "/studio");
  const fetch = vi.fn(async (url: string) =>
    Response.json(url.endsWith("/options") ? { providers: [], links: false, audio: false } : []),
  );
  vi.stubGlobal("fetch", fetch);
  render(<App />);
  await screen.findByText(/AI needs a model/);
  const before = fetch.mock.calls.length;
  fireEvent.click(screen.getByText(/Load sweep/));
  const read = () => JSON.parse((screen.getByLabelText("Rule JSON") as HTMLTextAreaElement).value);
  expect(read()).toMatchObject({ version: "v2", trigger: "rejection", confirmation: "fvg_retest", wait_bars: 6 });
  fireEvent.change(screen.getByLabelText(/Confirm within/), { target: { value: "9" } });
  expect(read().wait_bars).toBe(9);
  fireEvent.change(screen.getByLabelText("Confirmation"), { target: { value: "none" } });
  expect(read().version).toBe("v1");
  expect(read()).not.toHaveProperty("confirmation");
  expect(read()).not.toHaveProperty("wait_bars");
  expect(fetch.mock.calls.length).toBe(before);
});

it("combines dragged and clicked blocks in the saved definition", async () => {
  window.history.pushState({}, "", "/studio");
  let saved: Record<string, unknown> | undefined;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    if (url.endsWith("/options")) return Response.json({ providers: [], links: false, audio: false });
    if (url.endsWith("/rules") && init.method === "POST") {
      saved = JSON.parse(String(init.body)).rule;
      return Response.json(["sample"]);
    }
    return Response.json([]);
  }));
  render(<App />);
  await screen.findByText(/AI needs a model/);
  const transfer = new Map<string, string>();
  const dataTransfer = { setData: transfer.set.bind(transfer), getData: transfer.get.bind(transfer) };
  fireEvent.dragStart(screen.getByText("M15 body"), { dataTransfer });
  fireEvent.drop(screen.getByText("Active rule"), { dataTransfer });
  for (const title of ["BOS", "Zone retest", "Signal wick", "Half + break-even", "Buy discount · sell premium"]) {
    fireEvent.click(screen.getByText(title));
  }
  fireEvent.click(screen.getByText("Save version"));
  expect(saved).toMatchObject({bias:"M15",structure:"bos",zone:"retest",stop_mode:"candle",management:"half_be",location:"value"});
});
