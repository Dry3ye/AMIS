import { PaperReview, type Review } from "./PaperReview";
import { useEffect, useState, useCallback, useRef } from "react";
import { Link } from "react-router-dom";
import { PageHeader } from "../components/UI";
import { listResearchDatasets, requestJson } from "../api";
import type { DatasetSummary } from "../types";
import "./Studio.css";
import "./Intelligence.css";

type Rule = { label: string; rule_id: string };
type Stats = {
  bars: number;
  trades: number;
  pnl: number;
  drawdown: number;
  expectancy_r: number | null;
  first: number;
  last: number;
  gaps: number;
  open_position: unknown;
};
type Run = Rule & {
  id: string;
  state: string;
  provider: string;
  instrument: string;
  dataset_id: string;
  starts_at: number;
  fixture: boolean;
  baseline: Stats;
  windows: (Stats & { decision: string })[];
  gated_pnl: number;
  paper: Partial<Stats> & { evaluation?: Review };
  sizing?: { mode: string; risk_usd: number };
  costs: Record<string, number>;
  revision: string;
};
const headers = { "X-AMIS-Research": "1", "Content-Type": "application/json" };
const utc = (ts: number) =>
  new Date(ts * 1000).toISOString().slice(0, 16).replace("T", " ");
const money = (n: number) => n.toFixed(2);
const fields = [
  ["spread_price", "Spread · price", 0.3],
  ["slippage_price", "Slippage · price", 0.05],
  ["fee_per_fill_usd", "Fee per fill · USD", 0.05],
  ["folds", "Windows · 2–8", 3],
] as const;

function Summary({ name, row }: { name: string; row: Stats }) {
  return (
    <tr>
      <td className="table-id">{name}</td>
      <td>{utc(row.first)}</td>
      <td>{row.bars}</td>
      <td>{row.gaps}</td>
      <td>{row.trades}</td>
      <td>{money(row.pnl)}</td>
      <td>{row.expectancy_r ?? "—"}</td>
      <td>{money(row.drawdown)}</td>
      <td>{row.open_position ? "Open" : "Flat"}</td>
    </tr>
  );
}

function Experiment({
  run,
  review,
  stop,
  busy,
}: {
  run: Run;
  review: () => void;
  stop: () => void;
  busy: boolean;
}) {
  const active = run.state === "active";
  const stale = Date.now() / 1000 > (run.paper.last ?? run.starts_at) + 600;
  return (
    <section
      className="panel research-chat studio"
      style={{ marginTop: 16, overflowWrap: "anywhere" }}
    >
      <div className="eyebrow">
        {run.instrument} · M5 · {run.provider} · {run.state}{" "}
        {run.fixture ? "· Synthetic history" : ""}
      </div>
      <h2>{run.label}</h2>
      {run.paper.evaluation ? (
        <PaperReview result={run.paper.evaluation} />
      ) : (
        <button
          className="button button-compact"
          disabled={busy}
          onClick={review}
        >
          Evaluate saved run
        </button>
      )}
      <p>
        {run.dataset_id} ·{" "}
        {run.sizing?.mode === "fixed_risk"
          ? "USD " + run.sizing.risk_usd + " risk"
          : "One unit"}{" "}
        · Starts {utc(run.starts_at)} UTC · Spread {run.costs.spread_price} ·
        Slippage {run.costs.slippage_price} · USD {run.costs.fee_per_fill_usd}{" "}
        per fill
      </p>
      <p>
        {run.paper.last
          ? "Last paper bar opened " + utc(run.paper.last) + " UTC"
          : "No paper bars received"}
        {active && stale ? " · Feed overdue or market closed" : ""}
      </p>
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              {[
                "Sample",
                "First open · UTC",
                "Bars",
                "Gaps",
                "Closed",
                "Net USD",
                "Mean R",
                "Closed DD · USD",
                "Position",
              ].map((h) => (
                <th key={h}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            <Summary name="Historical" row={run.baseline} />
            {run.paper.bars ? (
              <Summary name="Paper" row={run.paper as Stats} />
            ) : null}
            {run.windows.map((w, i) => (
              <Summary
                key={i}
                row={w}
                name={"W" + (i + 1) + " · " + w.decision}
              />
            ))}
          </tbody>
        </table>
      </div>
      <p>
        Walk-forward net USD {money(run.gated_pnl)} · Each window starts flat.
        Include only after 30 prior closed trades with positive cumulative net
        P&amp;L. Skipped rows show hypothetical results.
      </p>
      <details>
        <summary>Run ID and historical checksum</summary>
        <code>
          {run.id} · {run.revision}
        </code>
      </details>
      {active && (
        <>
          <p>From backend with the Python environment active, run</p>
          <code>
            python -m atos.forward_feed {run.id}{" "}
            {run.provider === "csv" ? "--csv candles.csv" : "--mt5"}
          </code>
          <div className="studio-actions">
            <button
              disabled={busy}
              className="button button-compact"
              onClick={stop}
            >
              Stop recording
            </button>
          </div>
        </>
      )}
    </section>
  );
}
export function Forward() {
  const params = new URLSearchParams(window.location.search);
  const [ruleId, chooseRule] = useState(params.get("rule") || "");
  const [dataset, chooseDataset] = useState(params.get("dataset") || "");
  const [rules, setRules] = useState<Rule[]>([]);
  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const [runs, setRuns] = useState<Run[]>([]);
  const [error, setError] = useState("");
  const [feedError, setFeedError] = useState("");
  const [busy, setBusy] = useState(false);
  const sequence = useRef(0);
  const refresh = useCallback(async () => {
    const ticket = ++sequence.current;
    try {
      const data = await requestJson<Run[]>("/forward", { headers });
      if (ticket === sequence.current) {
        setRuns(data);
        setFeedError("");
      }
    } catch (e) {
      if (ticket === sequence.current) setFeedError(String(e));
    }
  }, []);
  useEffect(() => {
    Promise.all([
      requestJson<Rule[]>("/studio/rules", { headers }),
      listResearchDatasets(),
    ])
      .then(([r, d]) => {
        setRules(r);
        setDatasets(
          d.filter(
            (x) =>
              ["XAUUSD", "US30", "US100", "GBPUSD", "EURUSD"].includes(
                x.symbol,
              ) && ["m5", "5m"].includes(x.timeframe.toLowerCase()),
          ),
        );
      })
      .catch((e) => setError(String(e)));
    void refresh();
    const timer = setInterval(refresh, 15000);
    return () => clearInterval(timer);
  }, [refresh]);
  async function post(path: string, body?: unknown) {
    setBusy(true);
    setError("");
    try {
      await requestJson("/forward" + path, {
        headers,
        method: "POST",
        body: JSON.stringify(body),
      });
      await refresh();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <PageHeader
        eyebrow="Research / Paper only"
        title="Forward Lab"
        description="Compare a frozen Studio rule with newly closed five-minute bars. No broker orders are sent."
      />
      <form
        className="panel research-chat studio"
        onSubmit={(e) => {
          e.preventDefault();
          const data = new FormData(e.currentTarget);
          if (!data.get("risk_usd")) data.delete("risk_usd");
          void post("", {
            ...Object.fromEntries(data),
            ...Object.fromEntries(
              fields.map(([key]) => [key, Number(data.get(key))]),
            ),
          });
        }}
      >
        <div className="studio-grid">
          <label className="form-label">
            Studio rule
            <select
              required
              name="rule_id"
              value={ruleId}
              onChange={(e) => chooseRule(e.target.value)}
            >
              <option value="">Choose a rule</option>
              {rules.map((r) => (
                <option key={r.rule_id} value={r.rule_id}>
                  {r.label} · {r.rule_id.slice(-6)}
                </option>
              ))}
            </select>
          </label>
          <label className="form-label">
            M5 history
            <select
              required
              name="dataset_id"
              value={dataset}
              onChange={(e) => chooseDataset(e.target.value)}
            >
              <option value="">Choose history</option>
              {datasets.map((d) => (
                <option key={d.dataset_id} value={d.dataset_id}>
                  {d.symbol} · {d.dataset_id}
                </option>
              ))}
            </select>
          </label>
          <label className="form-label">
            Paper feed
            <select name="provider">
              <option value="csv">CSV · local file</option>
              <option value="mt5">MT5 · read only</option>
            </select>
          </label>
          <label className="form-label">
            Risk USD per trade
            <input
              name="risk_usd"
              type="number"
              min="0.01"
              max="1000000"
              step="0.01"
              defaultValue={params.get("risk_usd") || ""}
              placeholder="Blank = 1 unit or FX lot"
            />
          </label>
          {fields.map(([key, label, value]) => (
            <label key={key} className="form-label">
              {label}
              <input
                name={key}
                required
                type="number"
                min={key === "folds" ? 2 : 0}
                max={key === "folds" ? 8 : 10000}
                step={key === "folds" ? 1 : "any"}
                key={dataset + key}
                defaultValue={
                  dataset === params.get("dataset") && params.has(key)
                    ? Number(params.get(key))
                    : ["GBPUSD", "EURUSD"].includes(
                          datasets.find((d) => d.dataset_id === dataset)
                            ?.symbol || "",
                        )
                      ? {
                          spread_price: 0.00012,
                          slippage_price: 0.00002,
                          fee_per_fill_usd: 0,
                          folds: 3,
                        }[key]
                      : value
                }
              />
            </label>
          ))}
        </div>
        <div className="studio-actions">
          <button className="button button-primary" disabled={busy}>
            {busy ? "Working…" : "Start paper test"}
          </button>
          <Link className="button" to="/data">
            Import history
          </Link>
          <Link className="button" to="/studio">
            Create rule
          </Link>
        </div>
        <small>
          Check costs for your instrument. Use XAUUSD, GBPUSD, EURUSD, US30 or
          US100. Gaps include market closures.
        </small>
        {(error || feedError) && <p role="alert">{error || feedError}</p>}
      </form>
      {runs.map((run) => (
        <Experiment
          key={run.id}
          run={run}
          busy={busy}
          review={() => void post("/" + run.id + "/evaluate")}
          stop={() => void post("/" + run.id + "/stop")}
        />
      ))}
    </>
  );
}
