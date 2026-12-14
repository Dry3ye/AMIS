import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { HistoryDownload, AuditButton } from "./pages/HistoryDownload";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("previews the downloaded pair before importing that exact revision", async () => {
  const refresh = vi.fn();
  let steps = 0;
  const posts: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, options: RequestInit) => {
      const body = JSON.parse(String(options.body));
      expect(body.instrument).toBe("US100");
      posts.push(url);
      let data: unknown;
      if (url.endsWith("/step")) {
        steps++;
        data =
          steps === 1
            ? {
                ready: false,
                completed: 1,
                total: 2,
                side: "bid",
                through: body.end,
              }
            : {
                ready: true,
                revision: "a".repeat(64),
                rows: 100,
                median_spread: 3.427,
                partial: 1,
                matched_minutes: 501,
                unmatched: 0,
                crossed: 0,
                empty_weekdays: ["2025-01-01"],
                validation: {
                  status: "warning",
                  errors: [],
                  warnings: [],
                  missing_bars: 1,
                },
              };
      } else {
        expect(body.revision).toBe("a".repeat(64));
        data = { dataset_id: "duk.test" };
      }
      return { ok: true, json: async () => data };
    }),
  );
  render(
    <MemoryRouter>
      <HistoryDownload refresh={refresh} />
    </MemoryRouter>,
  );
  fireEvent.change(screen.getByLabelText("Market"), {
    target: { value: "US100" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Download and review" }));
  await screen.findByText("3.427");
  expect(posts).toEqual(["/api/v1/history/step", "/api/v1/history/step"]);
  expect(screen.getByRole("alert").textContent).toContain("2025-01-01");
  fireEvent.click(
    screen.getByRole("button", { name: "Save reviewed history" }),
  );
  expect((await screen.findByRole("link")).getAttribute("href")).toBe(
    "/studio?dataset=duk.test&observed_spread=3.427",
  );
  expect(refresh).toHaveBeenCalledTimes(1);
});
it("shows flat-bar diagnostics for an existing import", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({
      ok: true,
      json: async () => ({
        flat: 24,
        longest: 12,
        saturday: 0,
        empty_weekdays: [],
      }),
    })),
  );
  render(<AuditButton id="example" />);
  fireEvent.click(screen.getByRole("button", { name: "Audit bars" }));
  expect((await screen.findByRole("status")).textContent).toContain(
    "24 flat bars",
  );
});
