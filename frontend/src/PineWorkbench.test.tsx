import { afterEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import App from "./App";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear(); });
it("reviews logic changes, queues research, charts final results and restores the original", async () => {
  window.history.pushState({}, "", "/pine/research");
  const source = '//@version=6\nstrategy("Fixture")\nif close > open\n    strategy.entry("L", strategy.long)';
  const candidate = source.replace("close > open", "close > open and close > close[1]");
  const metrics = { trade_count: 4, net_pnl: 20, max_close_drawdown: 5, rejected_orders: 0, open_position: null, equity_curve: [{ time: "2025-01-17T00:00:00+00:00", equity: 10000, drawdown: 0 }, { time: "2025-01-20T00:00:00+00:00", equity: 10020, drawdown: 0 }], trades: [] };
  const proposal = { proposal_id: "proposal.1", interpretation: "Compare an entry condition", candidates: [{ label: "Momentum condition", hypothesis: "Require a rising close.", source: candidate, sha256: "source.hash", diff: "+ and close > close[1]", origin: "builtin" }], rejected: [], provider: "builtin" };
  const report = { job_id: "job.1", status: "candidate_evaluated", selection_reason: "Training and validation improved", original_source: source, exported_source: candidate, diff: proposal.candidates[0].diff, selected: proposal.candidates[0], baseline_training: metrics, baseline_validation: metrics, baseline_final: metrics, selected_validation: metrics, selected_final: metrics, cost_stress: metrics, split: { training_bars: 3000, validation_bars: 1000, final_bars: 1000, validation_start: "2025-01-13", final_start: "2025-01-17", final_end: "2025-01-21" }, trials: [], walk_forward: [], sensitivity: [], warnings: [], reused_final: false, final_passed_exploratory_screen: true };
  let submitted: Record<string, unknown> | undefined;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    let data: unknown = [];
    if (url.endsWith("/capabilities")) data = { providers: ["builtin", "ollama"] };
    if (url.endsWith("/datasets")) data = [{ dataset_id: "history", symbol: "TEST", timeframe: "5m", rows: 5000, spec: { tick_size: .01, multiplier: 1, quantity_step: 1, minimum_quantity: 1, quote_currency: "USD" } }];
    if (url.endsWith("/inspect")) data = { inputs: [], note: "Compatibility checked" };
    if (url.endsWith("/proposals")) data = proposal;
    if (url.endsWith("/jobs") && init?.method === "POST") { submitted = JSON.parse(String(init.body)); data = { job_id: "job.1", status: "queued" }; }
    if (url.endsWith("/jobs/job.1")) data = { job_id: "job.1", status: "completed", report, progress: { phase: "completed", evaluations: 9, total_budget: 256 } };
    return { ok: true, json: async () => data };
  }));
  render(<App />);
  await screen.findAllByRole("option", { name: /TEST · 5m/ });
  fireEvent.change(screen.getByLabelText("Pine v6 source"), { target: { value: source } });
  fireEvent.click(screen.getByRole("button", { name: "Inspect compatibility" }));
  await screen.findByText(/Parsed successfully/);
  fireEvent.change(screen.getByLabelText("Research dataset"), { target: { value: "history" } });
  expect((screen.getByLabelText("Tick size") as HTMLInputElement).value).toBe("0.01");
  fireEvent.click(screen.getByRole("button", { name: "Draft rule changes" }));
  await screen.findByText("Compare an entry condition");
  fireEvent.click(screen.getByLabelText("Include Momentum condition"));
  fireEvent.click(screen.getByRole("button", { name: "Run full research" }));
  await screen.findByRole("button", { name: "Download complete Pine" });
  expect(submitted?.proposal_candidates).toEqual(["source.hash"]);
  expect(submitted?.source).toBe(source);
  expect(submitted?.dataset_id).toBe("history");
  expect(screen.getByRole("img", { name: "Final-period equity comparison" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Drawdown" }));
  expect(screen.getByRole("img", { name: "Final-period drawdown comparison" })).toBeTruthy();
  expect((screen.getByLabelText("Selected complete Pine") as HTMLTextAreaElement).value).toBe(candidate);
  fireEvent.click(screen.getByRole("button", { name: "Restore original in editor" }));
  expect((screen.getByLabelText("Pine v6 source") as HTMLTextAreaElement).value).toBe(source);
  expect((screen.getByRole("button", { name: "Run full research" }) as HTMLButtonElement).disabled).toBe(true);
});

it("requires cloud consent for OpenRouter and identifies its upstream provider", async () => {
  window.history.pushState({}, "", "/pine/research");
  let requested: Record<string, unknown> | undefined;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    let data: unknown = [];
    if (url.endsWith("/capabilities")) data = { providers: ["builtin", "openrouter"] };
    if (url.endsWith("/inspect")) data = { inputs: [], note: "Parsed" };
    if (url.endsWith("/proposals")) { requested = JSON.parse(String(init.body)); data = { proposal_id: "router", interpretation: "OpenRouter draft", candidates: [], rejected: [], provider: "openrouter" }; }
    return { ok: true, json: async () => data };
  }));
  render(<App />);
  await screen.findByRole("option", { name: "OpenRouter · free cloud models" });
  fireEvent.change(screen.getByLabelText("Pine v6 source"), { target: { value: '//@version=6\nstrategy("Test")' } });
  fireEvent.click(screen.getByRole("button", { name: "Inspect compatibility" }));
  await screen.findByText(/Parsed successfully/);
  fireEvent.change(screen.getByLabelText("Proposal provider"), { target: { value: "openrouter" } });
  const draft = screen.getByRole("button", { name: "Draft rule changes" }) as HTMLButtonElement;
  expect(draft.disabled).toBe(true);
  fireEvent.click(screen.getByRole("checkbox", { name: /Send this strategy source and goal to OpenRouter and its selected model provider/ }));
  expect(draft.disabled).toBe(false);
  fireEvent.click(draft);
  await screen.findByText("OpenRouter draft");
  expect(requested?.provider).toBe("openrouter");
  expect(requested?.cloud_consent).toBe(true);
});


it("shows drafting progress and the failure beside the draft button, then allows retry", async () => {
  window.history.pushState({}, "", "/pine/research");
  let finishDraft: ((response: unknown) => void) | undefined;
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    let data: unknown = [];
    if (url.endsWith("/capabilities")) data = { providers: ["builtin", "openrouter"] };
    if (url.endsWith("/inspect")) data = { inputs: [], note: "Parsed" };
    if (url.endsWith("/proposals")) return new Promise((resolve) => { finishDraft = resolve; });
    return { ok: true, json: async () => data };
  }));
  render(<App />);
  await screen.findByRole("option", { name: "OpenRouter · free cloud models" });
  fireEvent.change(screen.getByLabelText("Pine v6 source"), { target: { value: '//@version=6\nstrategy("Test")' } });
  fireEvent.click(screen.getByRole("button", { name: "Inspect compatibility" }));
  await screen.findByText(/Parsed successfully/);
  fireEvent.change(screen.getByLabelText("Proposal provider"), { target: { value: "openrouter" } });
  fireEvent.click(screen.getByRole("checkbox", { name: /Send this strategy source and goal to OpenRouter/ }));
  fireEvent.click(screen.getByRole("button", { name: "Draft rule changes" }));
  const pending = await screen.findByRole("button", { name: "Drafting rule changes…" }) as HTMLButtonElement;
  expect(pending.disabled).toBe(true);
  expect(screen.getByText(/Waiting for OpenRouter/)).toBeTruthy();
  await act(async () => { finishDraft?.({ ok: false, json: async () => ({ detail: "OpenRouter hit the output-token limit" }) }); });
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("output-token limit");
  expect(alert.closest("section")?.id).toBe("research-edit");
  expect((screen.getByRole("button", { name: "Draft rule changes" }) as HTMLButtonElement).disabled).toBe(false);
});
