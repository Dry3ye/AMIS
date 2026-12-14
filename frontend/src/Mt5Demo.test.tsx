import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import App from "./App";
import type { Mt5DemoSnapshot } from "./types";

// These are simulated fixtures. They do not represent a real XM connection.
const snapshot: Mt5DemoSnapshot = {
  status: "connected", reason: "ready", captured_at: "2026-10-31T12:00:00Z",
  account: {
    mode: "demo", login_suffix: "678", currency: "USD", balance: 10000, equity: 10012.5, profit: 12.5,
    account_trading_allowed: false, terminal_trading_allowed: false,
    external_api_trading_disabled: true, dll_import_allowed: false,
  },
  quotes: [{ symbol: "EURUSD", bid: 1.0843, ask: 1.0844, digits: 5, time: "2026-10-31T11:59:00Z" }],
  positions: [{ ticket: "9876543210987654321", symbol: "EURUSD", side: "buy", volume: 0.1,
    open_price: 1.08421, current_price: 1.08435, profit: 12.5, digits: 5, opened_at: null }],
};
const noData = (status: "not_configured" | "blocked" | "unavailable", reason: string): Mt5DemoSnapshot => ({
  status, reason, captured_at: null, account: null, quotes: [], positions: [],
});
const response = (body: unknown) => ({ ok: true, json: async () => body });
const fetchMock = vi.fn();

beforeEach(() => {
  window.history.replaceState({}, "", "/mt5-demo");
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("optional MT5 demo monitor (simulated responses)", () => {
  it("starts with an honest not-configured state and no sample account data", async () => {
    fetchMock.mockResolvedValue(response(noData("not_configured", "not_configured")));
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Not configured" })).not.toBeNull();
    expect(screen.getByText(/The optional demo gateway is not configured/)).not.toBeNull();
    expect(screen.getByText(/never a live account or trading password/i)).not.toBeNull();
    expect(screen.queryByText("10,000.00")).toBeNull();
    expect(screen.queryByRole("heading", { name: "Latest quotes" })).toBeNull();
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/mt5-demo/snapshot", expect.objectContaining({
      signal: expect.any(AbortSignal), cache: "no-store",
    }));
  });

  it("renders verified demo quotes and positions without any order control", async () => {
    fetchMock.mockResolvedValue(response(snapshot));
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Demo connected" })).not.toBeNull();
    expect(screen.getByText("10,000.00")).not.toBeNull();
    expect(screen.getByText("10,012.50")).not.toBeNull();
    expect(screen.getByText("1.08430")).not.toBeNull();
    expect(screen.getByText("1.08440")).not.toBeNull();
    expect(screen.getByText("#9876543210987654321")).not.toBeNull();
    expect(screen.getByText(/Snapshots are point-in-time and may be delayed/)).not.toBeNull();
    expect(screen.queryByRole("button", { name: /buy|sell|order|trade/i })).toBeNull();
  });

  it("distinguishes unavailable quotes and an empty positions list", async () => {
    fetchMock.mockResolvedValue(response({
      ...snapshot, quotes: [{ ...snapshot.quotes[0], bid: null, ask: null, time: null }], positions: [],
    }));
    render(<App />);
    expect(await screen.findByText("No open positions")).not.toBeNull();
    expect(screen.getByText(/demo account reported no open positions/)).not.toBeNull();
    expect(screen.queryByText("1.08430")).toBeNull();
  });

  it("preserves available precision when the terminal does not report symbol digits", async () => {
    fetchMock.mockResolvedValue(response({
      ...snapshot, quotes: [{ ...snapshot.quotes[0], bid: 1.08430234, ask: 1.08440234, digits: null }],
    }));
    render(<App />);
    expect(await screen.findByText("1.08430234")).not.toBeNull();
  });

  it("hides old data while refreshing and reports a failed demo check", async () => {
    let resolveNext!: (value: unknown) => void;
    fetchMock.mockResolvedValueOnce(response(snapshot)).mockImplementationOnce(() => new Promise((resolve) => { resolveNext = resolve; }));
    render(<App />);
    await screen.findByText("10,000.00");
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    expect(screen.queryByText("10,000.00")).toBeNull();
    await act(async () => resolveNext(response(noData("blocked", "account_not_demo"))));
    expect(await screen.findByRole("heading", { name: "Safety check blocked" })).not.toBeNull();
    expect(screen.getByText(/account is not confirmed as demo/)).not.toBeNull();
    expect(screen.queryByText("10,000.00")).toBeNull();
  });

  it.each([
    { ...snapshot, account: { ...snapshot.account!, mode: "real" } },
    { ...snapshot, account: { ...snapshot.account!, account_trading_allowed: true } },
    { ...snapshot, account: { ...snapshot.account!, external_api_trading_disabled: false } },
    { ...snapshot, status: "blocked", reason: "account_not_demo" },
  ])("refuses to render unverified account data from an invalid response", async (invalid) => {
    fetchMock.mockResolvedValue(response(invalid));
    render(<App />);
    expect(await screen.findByText(/invalid or unverified snapshot/)).not.toBeNull();
    expect(screen.queryByText("10,000.00")).toBeNull();
    expect(screen.queryByRole("heading", { name: "Demo connected" })).toBeNull();
  });

  it("times out without retaining stale data and permits retry", async () => {
    vi.useFakeTimers();
    try {
      fetchMock.mockImplementation(() => new Promise(() => {}));
      render(<App />);
      act(() => { vi.advanceTimersByTime(15_000); });
      expect(screen.getByText(/snapshot request timed out/)).not.toBeNull();
      fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
      expect(fetchMock).toHaveBeenCalledTimes(2);
    } finally { vi.useRealTimers(); }
  });

  it("aborts the outstanding request when leaving the page", async () => {
    fetchMock.mockImplementation(() => new Promise(() => {}));
    render(<App />);
    const signal = fetchMock.mock.calls[0][1].signal as AbortSignal;
    fireEvent.click(screen.getByRole("link", { name: "Pairs backtest" }));
    await waitFor(() => expect(signal.aborted).toBe(true));
  });
});
