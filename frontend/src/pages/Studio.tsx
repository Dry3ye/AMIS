import { RuleBoard, extras } from "./RuleBoard";
import { IdeaBuilder } from "./IdeaBuilder";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { PageHeader } from "../components/UI";
import { listResearchDatasets, requestJson } from "../api";
import type { DatasetSummary } from "../types";
import "./Intelligence.css";
import "./Studio.css";

const defaults = {
  version: "v1",
  trigger: "momentum",
  direction: "both",
  session: "both",
  location: "any",
  lookback: 12,
  threshold: 0.5,
  stop_atr: 1.5,
  target_r: 1.5,
};
export type Rule = typeof defaults & Partial<Record<keyof typeof extras, string>> & { confirmation?: string; wait_bars?: number };
const confirmations: Record<string, string> = {
  none: "Immediate signal",
  fvg: "Fair value gap",
  fvg_retest: "Fair value gap then retest",
  close_break: "Close beyond the previous candle",
  engulfing: "Engulf the previous body",
};
const minimumWait = (kind: string) =>
  kind === "fvg_retest" ? 3 : kind === "fvg" ? 2 : 1;
type Saved = {
  label: string;
  rule_id: string;
  definition: Rule;
  parent_id: string | null;
};
type Trial = {
  run_id: string;
  model: string;
  trade_count: number;
  net_pnl: number;
  expectancy_r: number | null;
  coverage: number | null;
  max_closed_drawdown: number | null;
  verdict: string;
  is_fixture: boolean;
};
const descriptions: Record<string, string> = {
  momentum: "Follow the move from the close N bars ago.",
  reversion: "Fade a deviation from the mean of the previous N closes.",
  breakout: "Follow a close beyond the prior N-bar range.",
  rejection:
    "Fade a wick through the prior N-bar range that closes back inside.",
};
function call<T>(path: string, body?: unknown) {
  return requestJson<T>("/studio/" + path, {
    headers: { "X-AMIS-Research": "1", "Content-Type": "application/json" },
    ...(body ? { method: "POST", body: JSON.stringify(body) } : {}),
  });
}
export function Studio() {
  const incoming = useLocation().state?.atlasText;
  const [data, setData] = useState<DatasetSummary[]>([]);
  const [saved, setSaved] = useState<Saved[]>([]);
  const [rule, setRule] = useState<Rule>(defaults);
  const [name, setName] = useState("Gold idea");
  const [dataset, setDataset] = useState("");
  const [generation, setGeneration] = useState(0);
  const [costs, setCosts] = useState([0.3, 0.05, 0.05]);
  const [context, setContext] = useState("");
  const [rows, setRows] = useState<Trial[]>([]);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const stop = useRef(false);
  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      listResearchDatasets(controller.signal),
      call<Saved[]>("rules"),
    ])
      .then(([ds, lib]) => {
        if (!controller.signal.aborted) {
          setData(ds);
          const selected = new URLSearchParams(window.location.search).get(
            "dataset",
          );
          if (
            selected &&
            ds.some(
              (d) =>
                d.dataset_id === selected &&
                ["5m", "m5"].includes(d.timeframe.toLowerCase()),
            )
          )
            setDataset(selected);
          setSaved(lib);
        }
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(String(e));
      });
    return () => {
      controller.abort();
      stop.current = true;
    };
  }, []);
  function load(s: Saved) {
    setRule(s.definition);
    setName(s.label.slice(0, 80));
    setError("");
  }
  async function run(mode: "save" | "single" | "discover") {
    stop.current = false;
    setBusy(true);
    setError("");
    setNote("Registering rules…");
    if (mode !== "save") {
      setRows([]);
      setContext(
        [
          dataset || "Synthetic XAUUSD",
          rule.trigger,
          rule.confirmation ? confirmations[rule.confirmation] + " within " + rule.wait_bars + " bars" : "Immediate",
          rule.direction,
          rule.session,
          rule.location,
          rule.average ?? "No average", rule.oscillator ?? "No oscillator",
          rule.bias ?? "No bias",
          rule.structure ?? "Any structure",
          rule.zone ?? "Any zone",
          rule.stop_mode === "candle" ? "Wick stop" : rule.stop_atr + " ATR stop",
          rule.management ?? "Fixed exit",
          rule.target_r + "R target",
          "Costs " + costs.join(" / "),
        ].join(" · "),
      );
    }
    try {
      const ids = await call<string[]>("rules", {
        label: name,
        rule,
        generation: mode === "discover" ? generation : null,
      });
      setSaved(await call<Saved[]>("rules"));
      if (mode === "save") {
        setNote("Saved " + ids[0]);
        return;
      }
      let count = 0;
      for (const id of ids) {
        if (stop.current) break;
        setNote("Running " + (count + 1) + " of " + ids.length);
        const result = await call<Trial>("trial", {
          rule_id: id,
          dataset_id: dataset || null,
          spread_price: costs[0],
          slippage_price: costs[1],
          fee_per_fill_usd: costs[2],
        });
        setRows((old) => [...old, result]);
        count++;
      }
      setNote(
        (count === ids.length ? "Complete" : "Stopped") +
          " · " +
          count +
          " of " +
          ids.length,
      );
    } catch (e) {
      setNote("Study interrupted");
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  function pick(key: keyof Rule, label: string, options: string[]) {
    return (
      <label className="form-label">
        {label}
        <select
          value={rule[key]}
          onChange={(e) => setRule({ ...rule, [key]: e.target.value })}
        >
          {options.map((v) => (
            <option key={v}>{v}</option>
          ))}
        </select>
      </label>
    );
  }
  function numeric(key: keyof Rule, label: string, min: number, max: number) {
    return (
      <label className="form-label">
        {label}
        <input
          type="number"
          required
          step={key === "lookback" || key === "wait_bars" ? 1 : "any"}
          min={min}
          max={max}
          value={Number.isNaN(rule[key]) ? "" : rule[key]}
          onChange={(e) => setRule({ ...rule, [key]: e.target.valueAsNumber })}
        />
      </label>
    );
  }
  return (
    <>
      <PageHeader
        eyebrow="RESEARCH WORKSPACE / STUDIO"
        title="Strategy Studio"
        description="Build a five-minute strategy or discover variations. Research only."
      />
      <IdeaBuilder
        incoming={incoming}
        locked={busy}
        apply={(value, label) => {
          setRule(value);
          setName(label);
          setError("");
          setNote(
            "AI draft loaded. Review the controls and select your dataset before testing.",
          );
        }}
      />
      <form
        className="panel research-chat studio"
        onSubmit={(e) => {
          e.preventDefault();
          if (busy) return;
          const action = (e.nativeEvent as SubmitEvent).submitter?.getAttribute(
            "value",
          );
          void run(
            action === "save" || action === "discover" ? action : "single",
          );
        }}
      >
        <fieldset disabled={busy}>
          <div className="studio-actions">
            <button
              type="button"
              className="button button-compact"
              onClick={() => {
                setRule({
                  ...defaults,
                  version: "v2",
                  trigger: "rejection",
                  threshold: 0,
                  confirmation: "fvg_retest",
                  wait_bars: 6,
                });
                setName("Sweep and first gap retest");
                setError("");
                setNote("Example loaded. Check the dataset, costs and rules before running.");
              }}
            >
              Load sweep → gap → retest example
            </button>
          </div>
          <div className="studio-grid">
            <label className="form-label">
              Saved versions
              <select
                value=""
                onChange={(e) => {
                  const s = saved.find((x) => x.rule_id === e.target.value);
                  if (s) load(s);
                }}
              >
                <option value="">Load a rule… ({saved.length})</option>
                {saved.map((s) => (
                  <option value={s.rule_id} key={s.rule_id}>
                    {s.label} · {s.rule_id.slice(-6)}
                  </option>
                ))}
              </select>
            </label>
            <label className="form-label">
              Strategy name
              <input
                required
                maxLength={80}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </label>
            <label className="form-label">
              Market history
              <select
                value={dataset}
                onChange={(e) => setDataset(e.target.value)}
              >
                <option value="">XAUUSD · synthetic fixture</option>
                {data
                  .filter((d) =>
                    ["m5", "5m"].includes(d.timeframe.toLowerCase()),
                  )
                  .map((d) => (
                    <option key={d.dataset_id} value={d.dataset_id}>
                      {d.symbol} · {d.dataset_id}
                    </option>
                  ))}
              </select>
            </label>
            <label className="form-label">
              Discovery round
              <select
                value={generation}
                onChange={(e) => setGeneration(+e.target.value)}
              >
                {Array.from({ length: 16 }, (_, i) => (
                  <option key={i} value={i}>
                    Round {i + 1}
                  </option>
                ))}
              </select>
            </label>
            {pick("trigger", "Trigger", Object.keys(descriptions))}
            <label className="form-label">
              Confirmation
              <select
                value={rule.confirmation ?? "none"}
                onChange={(e) => {
                  const kind = e.target.value;
                  const next = { ...rule, version: kind === "none" ? "v1" : "v2" };
                  if (kind === "none") {
                    delete next.confirmation;
                    delete next.wait_bars;
                  } else {
                    next.confirmation = kind;
                    next.wait_bars = Math.max(minimumWait(kind), rule.wait_bars || 6);
                  }
                  setRule(next);
                }}
              >
                {Object.entries(confirmations).map(([k, label]) => (
                  <option key={k} value={k}>{label}</option>
                ))}
              </select>
            </label>
            {rule.confirmation && numeric("wait_bars", "Confirm within · bars", minimumWait(rule.confirmation), 24)}
            {pick("direction", "Direction", ["both", "long", "short"])}
            {pick("session", "Session", ["both", "London", "NewYork"])}
            {numeric("lookback", "Lookback N · bars", 3, 48)}
            {numeric("threshold", "Minimum move · ATR", 0, 5)}
            {rule.stop_mode !== "candle" && numeric("stop_atr", "Signal stop · ATR", 0.7, 2.5)}
            {numeric("target_r", "Fill target · R", rule.management ? 1.000001 : 0.5, 5)}
          </div>
          <RuleBoard rule={rule} change={setRule} locked={busy} />
          <p className="study-caption">
            {descriptions[rule.trigger]} Value buys below the previous 48-bar
            midpoint and sells above it. Extension reverses this filter. One
            signal per selected session.
          </p>
          {rule.confirmation && (
            <p className="study-caption">
              The first setup fixes direction for {rule.wait_bars} more M5 bars.
              {rule.confirmation.startsWith("fvg") && " The first directional three-bar gap must start on or after the setup."}
              {rule.confirmation === "fvg_retest" && " Wait for a later touch. A close through the far edge cancels it."}
              {" "}Enter at the next open after confirmation. The ATR stop uses the confirmation close.
            </p>
          )}
          <details>
            <summary>Costs · {costs.join(" / ")} · fixed one unit</summary>
            <div className="studio-grid">
              {["Spread in price", "Slippage per fill", "USD per fill"].map(
                (v, i) => (
                  <label className="form-label" key={v}>
                    {v}
                    <input
                      required
                      type="number"
                      min={0}
                      max={10000}
                      step="any"
                      value={Number.isNaN(costs[i]) ? "" : costs[i]}
                      onChange={(e) =>
                        setCosts(
                          costs.map((x, j) =>
                            i === j ? e.target.valueAsNumber : x,
                          ),
                        )
                      }
                    />
                  </label>
                ),
              )}
            </div>
          </details>
          <details>
            <summary>Import or copy rule JSON</summary>
            <JsonEditor rule={rule} apply={setRule} />
          </details>
          <p className="study-caption">
            Discovery runs your rule plus four generated alternatives. Each
            round changes triggers, lookbacks and thresholds while preserving
            risk and session settings. Identical rules reuse their first saved
            name.
          </p>
          <div className="studio-actions">
            <button className="button" value="save">
              Save version
            </button>
            <button className="button" value="single">
              Test my rule
            </button>
            <button className="button button-primary" value="discover">
              Discover and compare
            </button>
          </div>
        </fieldset>
        {busy && (
          <button
            type="button"
            className="button"
            onClick={() => {
              stop.current = true;
              setNote("Stopping after current trial");
            }}
          >
            Stop after trial
          </button>
        )}
        <p role="status">{note}</p>
        {error && <p role="alert">{error}</p>}
      </form>
      {rows.length > 0 && (
        <section className="panel research-chat">
          <h2>Exploratory results</h2>
          <p>{context}</p>
          <p className="study-caption">
            Select a run to inspect trades. Coverage counts both sessions even
            for single-session rules. Fewer than 30 trades is insufficient. No
            independent holdout has been tested.
          </p>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  {[
                    "Trigger · N · ATR",
                    "Trades",
                    "Net USD",
                    "R / trade",
                    "Max DD USD",
                    "Coverage",
                    "Screen",
                    "Rule",
                  ].map((h) => (
                    <th key={h}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => {
                  const s = saved.find((x) => x.rule_id === r.model);
                  const d = s?.definition;
                  return (
                    <tr key={r.run_id}>
                      <td>
                        <Link
                          className="inline-link"
                          to={
                            "/session-lab?run=" + encodeURIComponent(r.run_id)
                          }
                        >
                          {d?.trigger}{d?.confirmation && " → " + d.confirmation} · {d?.lookback} · {d?.threshold}
                          <br />
                          {r.run_id}
                        </Link>
                      </td>
                      <td>{r.trade_count}</td>
                      <td>{r.net_pnl.toFixed(2)}</td>
                      <td>{r.expectancy_r?.toFixed(3) ?? "—"}</td>
                      <td>{r.max_closed_drawdown?.toFixed(2) ?? "—"}</td>
                      <td>
                        {r.coverage == null
                          ? "—"
                          : (100 * r.coverage).toFixed(1) + "%"}
                      </td>
                      <td>{r.is_fixture ? "Synthetic" : r.verdict}</td>
                      <td>
                        <button
                          className="button"
                          disabled={busy || !s}
                          onClick={() => s && load(s)}
                        >
                          Load
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  );
}

function JsonEditor({
  rule,
  apply,
}: {
  rule: Rule;
  apply: (value: Rule) => void;
}) {
  const [text, setText] = useState(JSON.stringify(rule, null, 2));
  const [error, setError] = useState("");
  useEffect(() => {
    setText(JSON.stringify(rule, null, 2));
    setError("");
  }, [rule]);
  return (
    <>
      <textarea
        aria-label="Rule JSON"
        spellCheck={false}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <button
        type="button"
        className="button"
        onClick={() => {
          try {
            const v = JSON.parse(text);
            const choices = {
              version: ["v1", "v2"],
              trigger: Object.keys(descriptions),
              direction: ["both", "long", "short"],
              session: ["both", "London", "NewYork"],
              location: ["any", "value", "extension"],
            };
            if (
              Object.keys(v).filter(k => !Object.hasOwnProperty.call(extras,k)).length !== Object.keys(defaults).length + (v.version === "v2" ? 2 : 0) ||
              Object.entries(extras).some(([k, values]) => k in v && !values.slice(1).includes(v[k])) ||
              (v.management && v.target_r <= 1) ||
              (v.version === "v2" && (
                !Object.keys(confirmations).includes(v.confirmation) ||
                v.confirmation === "none" ||
                !Number.isInteger(v.wait_bars) ||
                v.wait_bars < minimumWait(v.confirmation) || v.wait_bars > 24
              )) ||
              Object.entries(choices).some(([k, c]) => !c.includes(v[k])) ||
              ["threshold", "lookback", "stop_atr", "target_r"].some(
                (k) => !Number.isFinite(v[k]),
              )
            )
              throw Error();
            apply(v);
          } catch {
            setError("Use the complete v1 or v2 rule format shown above.");
          }
        }}
      >
        Apply JSON
      </button>
      {error && <p role="alert">{error}</p>}
    </>
  );
}
