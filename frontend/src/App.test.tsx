import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import App from "./App";

const fetchMock = vi.fn();

beforeEach(() => {
  window.history.replaceState({}, "", "/");
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("application routes", () => {
  it("loads the canonical health endpoint and navigates to backtests", async () => {
    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ status: "ok", service: "atos" }),
    });
    render(<App />);

    expect(await screen.findByText(/"status": "ok"/)).not.toBeNull();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/health",
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
    fireEvent.click(screen.getByRole("link", { name: "Backtest" }));
    expect(screen.getByRole("heading", { name: "Run Backtest" })).not.toBeNull();
  });

  it("shows an unavailable readiness response from the API", async () => {
    fetchMock.mockResolvedValueOnce({
      ok: false,
      status: 503,
      json: async () => ({ status: "unavailable", checks: { database: { status: "unavailable" } } }),
    });
    render(<App />);

    expect(await screen.findByText(/"status": "unavailable"/)).not.toBeNull();
  });

  it("shows a useful error if the health request cannot reach the API", async () => {
    fetchMock.mockRejectedValueOnce(new Error("offline"));
    render(<App />);

    expect((await screen.findByRole("alert")).textContent).toMatch(/Could not load system health/);
    expect(screen.queryByText("Loading...")).toBeNull();
  });

  it("cancels an in-flight health request when leaving the overview", () => {
    let signal: AbortSignal | undefined;
    fetchMock.mockImplementationOnce((_url: string, options: { signal: AbortSignal }) => {
      signal = options.signal;
      return new Promise(() => {});
    });
    render(<App />);

    fireEvent.click(screen.getByRole("link", { name: "Backtest" }));
    expect(signal?.aborted).toBe(true);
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
    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ run_id: "run.test", bars: 390, fills: 12, metrics: {} }),
    });
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Run Backtest" }));

    expect(await screen.findByText("Run ID: run.test")).not.toBeNull();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/backtest",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ strategy: "strat.statarb.pairs", seed: 42, n_flat: 180 }),
      }),
    );
  });

  it("shows the server's problem detail", async () => {
    fetchMock.mockResolvedValueOnce({
      ok: false,
      status: 422,
      statusText: "Unprocessable Entity",
      json: async () => ({ detail: "Invalid configuration" }),
    });
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Run Backtest" }));

    expect(await screen.findByText("Error: Invalid configuration")).not.toBeNull();
    expect((screen.getByRole("button", { name: "Run Backtest" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("shows a network error and permits retrying", async () => {
    fetchMock.mockRejectedValueOnce(new Error("offline"));
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Run Backtest" }));

    expect(await screen.findByText(/Could not reach the API/)).not.toBeNull();
    expect((screen.getByRole("button", { name: "Run Backtest" }) as HTMLButtonElement).disabled).toBe(false);
  });
});
