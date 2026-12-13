import { afterEach, it, expect, vi } from "vitest";
import { render, screen, fireEvent, cleanup } from "@testing-library/react";
import { IdeaBuilder } from "./pages/IdeaBuilder";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("carries questions into revisions and requires review before loading a rule", async () => {
  const apply = vi.fn();
  const rule = { trigger: "momentum" };
  const calls: string[] = [];
  const request = vi.fn(async (url: string, init: RequestInit) => {
    if (url.endsWith("/options"))
      return Response.json({
        providers: ["ollama", "openai"],
        links: true,
        audio: true,
      });
    expect(url.endsWith("/draft")).toBe(true);
    const body = JSON.parse(String(init.body));
    expect(body.provider).toBe("ollama");
    expect(body.cloud_consent).toBe(false);
    calls.push(body.notes);
    return Response.json({
      name: "Sample",
      interpretation: "Momentum",
      evidence: ["break"],
      assumptions: [],
      questions: calls.length === 1 ? ["Which session?"] : [],
      unsupported: [],
      rule: calls.length === 1 ? null : rule,
    });
  });
  vi.stubGlobal("fetch", request);
  render(<IdeaBuilder apply={apply} locked={false} />);
  await screen.findByRole("option", { name: /ollama/i });
  fireEvent.click(screen.getByText("Add example"));
  fireEvent.click(screen.getByText("Draft strategy"));
  await screen.findByText("Which session?");
  expect(screen.queryByText("Use reviewed rules")).toBeNull();
  fireEvent.change(screen.getByPlaceholderText(/Answer the questions/), {
    target: { value: "London only" },
  });
  fireEvent.click(screen.getByText("Apply answers and revise"));
  const use = await screen.findByText("Use reviewed rules");
  expect(calls[1]).toContain("Which session?");
  expect(calls[1]).toContain("London only");
  fireEvent.click(use);
  expect(apply).not.toHaveBeenCalled();
  fireEvent.click(screen.getByLabelText(/I reviewed/));
  fireEvent.click(use);
  expect(apply).toHaveBeenCalledWith(rule, "Sample");
  expect(request).toHaveBeenCalledTimes(3);
});
