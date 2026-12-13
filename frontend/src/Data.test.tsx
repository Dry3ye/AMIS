import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import App from "./App";

const fetchMock = vi.fn();
const response = (body: unknown, status = 200) => ({
  ok: status >= 200 && status < 300,
  status,
  statusText: "Error",
  json: async () => body,
});

const HEADER = "timestamp,open,high,low,close\n";
function csv(rows = 4): string {
  const lines = [HEADER];
  for (let index = 0; index < rows; index += 1) {
    const minute = String((index * 5) % 60).padStart(2, "0");
    lines.push(`2026-01-05T08:${minute}:00+00:00,2400,2401,2399,2400.5\n`);
  }
  return lines.join("");
}

const validReport = {
  status: "valid", rows: 4, missing_bars: 0, scheduled_closures: 0,
  errors: [], warnings: [],
};

const preview = {
  filename: "xau.csv", checksum: "da19ad99ad1bd73d", size_bytes: 100, timeframe: "5m",
  instrument_id: "XAUUSD", rows: 4, first_ts: "2026-01-05T08:00:00+00:00",
  last_ts: "2026-01-05T08:15:00+00:00", validation: validReport,
  preview: [], spec: {},
};

beforeEach(() => {
  window.history.replaceState({}, "", "/data");
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function mockData({ datasets: rows = [] as unknown[] } = {}) {
  fetchMock.mockImplementation((url: string, options?: RequestInit) => {
    if (url === "/api/v1/research/datasets" && !options?.method) return Promise.resolve(response(rows));
    if (url === "/api/v1/research/datasets/preview") return Promise.resolve(response(preview));
    if (url === "/api/v1/research/datasets" && options?.method === "POST") {
      return Promise.resolve(response({
        dataset_id: "xau", instrument_id: "XAUUSD", provider_symbol: "XAUUSD", timeframe: "5m",
        rows: 4, checksum: "da19ad99ad1bd73d", first_ts: preview.first_ts, last_ts: preview.last_ts,
        validation: validReport, spec: {},
      }, 201));
    }
    throw new Error(`Unexpected request ${url}`);
  });
}

function upload(text = csv()) {
  const input = document.querySelector<HTMLInputElement>('input[type="file"]');
  if (!input) throw new Error("no file input");
  const file = new File([text], "xau.csv", { type: "text/csv" });
  fireEvent.change(input, { target: { files: [file] } });
}

describe("market data import", () => {
  it("explains the CSV contract and that validation precedes writes", async () => {
    mockData();
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Market data" })).not.toBeNull();
    expect(screen.getByText(/timestamp,open,high,low,close/)).not.toBeNull();
    expect(screen.getByText(/VALIDATION RUNS BEFORE ANY WRITE/)).not.toBeNull();
  });

  it("import is disabled until a validated preview exists", async () => {
    mockData();
    render(<App />);
    await screen.findByRole("heading", { name: "Market data" });
    expect(screen.getByRole("button", { name: /Import dataset/ }).hasAttribute("disabled")).toBe(true);
    upload();
    await screen.findByText(/KB · sha256/);
    expect(screen.getByRole("button", { name: /Import dataset/ }).hasAttribute("disabled")).toBe(true);
  });

  it("imports from a status-only validation response and refreshes the dataset list", async () => {
    mockData();
    render(<App />);
    await screen.findByRole("heading", { name: "Market data" });
    upload();
    await screen.findByText(/KB · sha256/);

    fireEvent.click(screen.getByRole("button", { name: /Validate/ }));
    expect(await screen.findByText("Scheduled closures")).not.toBeNull();

    fireEvent.click(screen.getByRole("button", { name: /Import dataset/ }));
    expect(await screen.findByText(/Imported xau/)).not.toBeNull();

    const bodies = fetchMock.mock.calls
      .filter(([url, options]) => url === "/api/v1/research/datasets" && (options as RequestInit)?.method === "POST")
      .map(([, options]) => JSON.parse(String((options as RequestInit).body)));
    expect(bodies[0].dataset_id).toBe("xau");
    expect(bodies[0].instrument_id).toBe("XAUUSD");
    expect(bodies[0].content.startsWith(HEADER)).toBe(true);
  });

  it("refuses a CSV with missing required columns before calling the API", async () => {
    mockData();
    render(<App />);
    await screen.findByRole("heading", { name: "Market data" });
    upload("time,open,high\n2026-01-05T08:00:00Z,1,2\n");
    expect(await screen.findByText(/missing column/)).not.toBeNull();
    expect(fetchMock.mock.calls.some(([url]) => url === "/api/v1/research/datasets/preview")).toBe(false);
  });

  it("lists imported datasets with their checksums", async () => {
    mockData({
      datasets: [{
        dataset_id: "ds.api", symbol: "XAUUSD", timeframe: "5m", source: "csv", rows: 4536,
        first_ts: "2026-01-05T07:00:00Z", last_ts: "2026-02-10T20:55:00Z",
        checksum: "da19ad99ad1bd73d8600ca43",
      }],
    });
    render(<App />);
    expect(await screen.findByText("ds.api")).not.toBeNull();
    expect(screen.getByText("4536")).not.toBeNull();
    expect(screen.getByText("da19ad99ad1b…")).not.toBeNull();
  });

  it("shows the empty state when nothing is imported", async () => {
    mockData();
    render(<App />);
    expect(await screen.findByText("No datasets imported")).not.toBeNull();
  });

  it("surfaces a validation error from the backend", async () => {
    fetchMock.mockImplementation((url: string) => {
      if (url === "/api/v1/research/datasets") return Promise.resolve(response([]));
      if (url === "/api/v1/research/datasets/preview") {
        return Promise.resolve(response({ detail: "timestamps are naive; acknowledge them as UTC" }, 422));
      }
      throw new Error(`Unexpected request ${url}`);
    });
    render(<App />);
    await screen.findByText("No datasets imported");
    upload();
    await screen.findByText(/KB · sha256/);
    fireEvent.click(screen.getByRole("button", { name: /Validate/ }));
    expect(await screen.findByText(/acknowledge them as UTC/)).not.toBeNull();
    await waitFor(() => expect(screen.getByRole("button", { name: /Import dataset/ }).hasAttribute("disabled")).toBe(true));
  });
});
