import { useEffect, useState } from "react";
import { requestJson } from "../api";

export const localSettings = {
  ai: false,
  provider: "offline",
  parallel: false,
  cloud_consent: false,
  objective: "Explore robust M5 session strategies",
  risk_usd: 12.5,
  capital: 2500,
  min_pf: 1.5,
  max_dd_pct: 5,
  min_trades: 30,
};
export type Settings = typeof localSettings;
type Capabilities = { missing: string[]; providers: string[] };
export type Insight = {
  source: string;
  advice?: string;
  tracking: string;
  feature?: string;
  effect?: number;
  prediction?: number;
  profile?: {
    bars: number;
    volatility: number;
    regime: string;
    ma_gross_pct: number;
  };
};
const fields = [
  ["capital", "Starting USD", 0.01, 100000000],
  ["risk_usd", "Risk USD per trade", 0.01, 1000000],
  ["min_pf", "Minimum profit factor", 1, 100],
  ["max_dd_pct", "Max intrabar DD · % of start", 0.01, 100],
  ["min_trades", "Minimum trades per stage", 30, 100000],
] as const;
export function ResearchAgent({
  value: v,
  change,
}: {
  value: Settings;
  change: (s: Settings) => void;
}) {
  const [caps, setCaps] = useState<Capabilities>();
  const [error, setError] = useState(false);
  useEffect(() => {
    const c = new AbortController();
    requestJson<Capabilities>("/discovery/capabilities", {
      signal: c.signal,
      headers: { "X-AMIS-Research": "1" },
    })
      .then((data) => {
        if (Array.isArray(data?.missing) && Array.isArray(data?.providers))
          setCaps(data);
        else setError(true);
      })
      .catch(() => {
        if (!c.signal.aborted) setError(true);
      });
    return () => c.abort();
  }, []);
  return (
    <section className="agent-box">
      <label>
        <input
          type="checkbox"
          checked={v.ai}
          disabled={!caps || !!caps.missing.length}
          onChange={(e) => change({ ...localSettings, ai: e.target.checked })}
        />{" "}
        Autonomous AI research
      </label>
      {error && (
        <p role="alert">
          AI availability check failed. Standard discovery is available.
        </p>
      )}
      {caps && caps.missing.length > 0 && (
        <p>
          Start with <code>bash amis.sh --ai</code> to install the optional
          research environment.
        </p>
      )}
      {v.ai && (
        <>
          <p>
            Train on one market. The first four trials explore rule families.
            After eight trials, tree models can rank new proposals when scores
            vary. Only the AMIS simulator determines results.
          </p>
          <div className="studio-grid">
            {fields.map(([key, label, min, max]) => (
              <label className="form-label" key={key}>
                {label}
                <input
                  type="number"
                  required
                  min={min}
                  max={max}
                  step={key === "min_trades" ? 1 : "any"}
                  value={Number.isFinite(v[key]) ? v[key] : ""}
                  onChange={(e) =>
                    change({ ...v, [key]: e.target.valueAsNumber })
                  }
                />
              </label>
            ))}
            <label className="form-label">
              Strategy adviser
              <select
                value={v.provider}
                onChange={(e) =>
                  change({
                    ...v,
                    provider: e.target.value,
                    cloud_consent: false,
                  })
                }
              >
                <option value="offline">Local ML only</option>
                <option
                  value="ollama"
                  disabled={!caps?.providers.includes("ollama")}
                >
                  Local ML + Ollama
                </option>
                <option
                  value="openai"
                  disabled={!caps?.providers.includes("openai")}
                >
                  Local ML + OpenAI
                </option>
              </select>
            </label>
          </div>
          {v.provider !== "offline" && (
            <label className="form-label">
              Adviser objective · one proposal at trial five
              <input
                required
                maxLength={600}
                value={v.objective}
                onChange={(e) =>
                  change({
                    ...v,
                    objective: e.target.value,
                    cloud_consent: false,
                  })
                }
              />
            </label>
          )}
          {v.provider === "openai" && (
            <label>
              <input
                type="checkbox"
                required
                checked={v.cloud_consent}
                onChange={(e) =>
                  change({ ...v, cloud_consent: e.target.checked })
                }
              />{" "}
              Allow one billable OpenAI request with the objective, instrument,
              training summary and first four rules and scores.
            </label>
          )}
          <p>
            <label>
              <input
                type="checkbox"
                checked={v.parallel}
                onChange={(e) => change({ ...v, parallel: e.target.checked })}
              />{" "}
              Parallel model fitting · two local workers
            </label>
          </p>
          <small>
            Minimums apply separately to training, validation and stressed
            validation. A campaign may have no qualifying finalist. Keep a
            further unseen dataset for independent testing.
          </small>
        </>
      )}
    </section>
  );
}
