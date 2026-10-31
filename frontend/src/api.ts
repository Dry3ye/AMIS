import type { Health } from "./types";

export const API_BASE = "/api/v1";

async function errorDetail(response: Response): Promise<string> {
  try {
    const body = await response.json();
    if (typeof body.detail === "string") return body.detail;
    if (Array.isArray(body.detail)) {
      const messages = body.detail.map((item: { loc?: unknown[]; msg?: unknown }) => {
        const field = item.loc?.slice(1).join(".");
        return typeof item.msg === "string" ? `${field ? `${field}: ` : ""}${item.msg}` : "Invalid input";
      });
      if (messages.length) return messages.join("; ");
    }
    return typeof body.title === "string" ? body.title : `${response.status} ${response.statusText}`;
  } catch {
    return `${response.status} ${response.statusText}`;
  }
}

export async function requestJson<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, options);
  } catch (error) {
    if (options.signal?.aborted) throw error;
    throw new Error("Could not reach the API. Check the backend and try again.");
  }
  if (!response.ok) throw new Error(await errorDetail(response));
  return response.json() as Promise<T>;
}

/** A 503 is a valid readiness report, not a transport failure. */
export async function requestHealth(signal: AbortSignal): Promise<Health> {
  const response = await fetch(`${API_BASE}/health`, { signal });
  if (!response.ok && response.status !== 503) throw new Error(await errorDetail(response));
  const report = await response.json() as Partial<Health>;
  if ((report.status !== "ok" && report.status !== "unavailable") || !report.checks) {
    throw new Error("Invalid health response");
  }
  return report as Health;
}
