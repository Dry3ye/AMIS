import {ResearchAgent,localSettings,type Insight,type Settings} from "./ResearchAgent";
import { Atlas, Evidence, type Blend } from "./Atlas";
import { useState, useEffect } from "react";
import { Link } from "react-router-dom";
import { PageHeader } from "../components/UI";
import { listResearchDatasets, requestJson } from "../api";
import type { DatasetSummary } from "../types";
import "./Intelligence.css";
import "./Studio.css";
import "./Discovery.css";

type Saved = { rule_id: string; label: string };
type Rule = {
  trigger: string;
  average?: string; oscillator?: string;
  bias?: string;
  structure?: string;
  zone?: string;
  stop_mode?: string;
  management?: string;
  confirmation?: string;
  wait_bars?: number;
  lookback: number;
  threshold: number;
  stop_atr: number;
  target_r: number;
  direction: string;
  session: string;
  location: string;
};
type Summary = { id: string; name: string; status: string };
type Market = {dataset_id:string; spread_price:number; slippage_price:number; fee_per_fill_usd:number};
type Entry = {
  agent?: Insight;profit_factor?:number|null;intrabar_dd_pct?:number;closed_dd_pct?:number;winning_only?:boolean;
  instrument?:string;
  markets?:Entry[];
  rule_id: string;
  rule: Rule;
  run_id: string;
  parent: string | null;
  index: number;
  stage: string;
  trades: number;
  days: number;
  both_days: number;
  mean_r: number | null;
  adjusted_r: number | null;
  score: number | null;
  net: number;
  drawdown: number | null;
  reason: string;
  london: number | null;
  new_york: number | null;
};
const defaults = {
  name: "Session discovery",
  dataset_id: "",
  seed_rule: "",
  explore_context: false,
  seed: 42,
  candidates: 12,
  minutes: 60,
  coverage: 80,
  spread_price: 0.3,
  slippage_price: 0.05,
  fee_per_fill_usd: 0.05,
};
type Study = {
  job_id: string;
  status: string;
  created_at: string;
  processed: number;
  total: number;
  progress: number;
  cancel_requested: boolean;
  checkpoint: { hypothesis: string; stage: string } | null;
  inputs: {
    context: { instrument: string; fixture: boolean; revision: string };
    atlas?:Blend;
    cut: string;
    plan: typeof defaults & Partial<Settings> & {markets?: Market[]};
    train_bars: number;
    later_bars: number;
  };
  result: { outcome: string } | null;
  error: string | null;
  rows: Entry[];
};
const headers = { "X-AMIS-Research": "1", "Content-Type": "application/json" };
const fmt = (v: number | null, d = 3) => (v == null ? "—" : v.toFixed(d));
const pct = (v: number | null) => (v == null ? "—" : fmt(100 * v, 1) + "%");
const running = (s?: string) => s === "queued" || s === "running";
const reasons: Record<string, string> = {
  insufficient: "Small sample",
  incomplete: "Incomplete run",
  coverage: "Low coverage",
  costs: "Nonpositive R",
  uncertain: "Uncertain",
  eligible: "Passed screen",
  profit_factor:"Low profit factor",drawdown:"Drawdown limit",
};

function rowsTable(rows: Entry[], onSeed: (r: Entry) => void) {
  return (
    <div className="table-scroll">
      <table className="data-table">
        <thead>
          <tr>
            {[
              "Trial / rule",
              "Trades",
              "Both days",
              "London",
              "New York",
              "Net USD",
              "Max DD USD",
              "R / trade",
              "Adjusted R",
              "Score",
              "Screen",
              "",
            ].map((h) => (
              <th key={h}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.index}>
              <td>
                <Link
                  className="inline-link"
                  to={"/session-lab?run=" + encodeURIComponent(r.run_id)}
                >
                  #{r.index} · {r.rule.trigger}{r.rule.confirmation && " → " + r.rule.confirmation + " (" + r.rule.wait_bars + " bars)"} ↗
                </Link>
                <br />
                <small>
                  {r.stage} · {r.rule.lookback} bars · {r.rule.threshold} ATR
                </small>
                {r.agent&&<><br/><small>{r.agent.source} · PF {r.winning_only?"no losses":fmt(r.profit_factor??null,2)} · intrabar DD {r.intrabar_dd_pct?.toFixed(2)}% · closed DD {r.closed_dd_pct?.toFixed(2)}%</small>
                {r.agent.feature&&<p>Predicted score {r.agent.prediction} · strongest tree contribution {r.agent.feature} ({r.agent.effect})</p>}
                {r.agent.advice&&<p>{r.agent.advice}</p>}
                <br/><Link className="inline-link" to={"/results/"+encodeURIComponent(r.run_id)}>Trade chart</Link></>}
                {r.markets && <details><summary>All markets · showing {r.instrument}</summary>
                  {r.markets.map(m=><p key={m.instrument}>
                    <Link className="inline-link" to={"/session-lab?run="+encodeURIComponent(m.run_id)}>{m.instrument} ↗</Link>
                    {" · "}{m.trades} trades · {fmt(m.mean_r)} R · London {pct(m.london)} · NY {pct(m.new_york)} · {reasons[m.reason]}
                  </p>)}
                </details>}
                <details>
                  <summary>Parameters</summary>
                  <p>
                    {r.rule.session} · {r.rule.direction} · {r.rule.location}
                    <br />
                    {[r.rule.average,r.rule.oscillator,r.rule.bias,r.rule.structure,r.rule.zone].filter(Boolean).join(" · ")}{" "}
                    {r.rule.stop_mode === "candle" ? "Wick stop" : r.rule.stop_atr+" ATR stop"} · {r.rule.target_r}R target · {r.rule.management ?? "fixed"}
                    <br />
                    {r.rule_id}
                    <br />
                    {r.parent ? "Parent " + r.parent : ""}
                    <br />
                    {r.days} traded dates
                  </p>
                </details>
              </td>
              <td>{r.trades}</td>
              <td>{r.both_days}</td>
              <td>{pct(r.london)}</td>
              <td>{pct(r.new_york)}</td>
              <td>{fmt(r.net, 2)}</td>
              <td>{fmt(r.drawdown, 2)}</td>
              <td>{fmt(r.mean_r)}</td>
              <td>{fmt(r.adjusted_r)}</td>
              <td>{fmt(r.score)}</td>
              <td className={r.reason === "eligible" ? "positive" : ""}>
                {reasons[r.reason] ?? r.reason}
              </td>
              <td>
                <button
                  className="button button-compact"
                  onClick={() => onSeed(r)}
                >
                  Use as seed
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
export function Discovery() {
  const [ai,setAI]=useState(localSettings);
  const [atlas,setAtlas]=useState<Blend|null>(null);
  const [markets,setMarkets]=useState<Market[]>([]);
  const [plan, setPlan] = useState(defaults);
  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const [rules, setRules] = useState<Saved[]>([]);
  const [catalog, setCatalog] = useState<Summary[]>([]);
  const [selected, setSelected] = useState("");
  const [study, setStudy] = useState<Study | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const [passedOnly,setPassedOnly]=useState(false);
  const [sort, setSort] = useState(true);
  const active =
    catalog.some((x) => running(x.status)) || running(study?.status);
  useEffect(() => {
    const c = new AbortController();
    const signal = c.signal;
    Promise.all([
      listResearchDatasets(signal),
      requestJson<Saved[]>("/studio/rules", { headers, signal }),
      requestJson<Summary[]>("/discovery", { headers, signal }),
    ])
      .then(([data, saved, items]) => {
        if (signal.aborted) return;
        setDatasets(
          data.filter(
            (d) =>
              ["5m", "m5"].includes(d.timeframe.toLowerCase()) &&
              d.rows <= 100000,
          ),
        );
        setRules(saved);
        setCatalog(items);
        setSelected((old) => old || items[0]?.id || "");
      })
      .catch((e) => {
        if (!signal.aborted) setError(String(e));
      });
    return () => c.abort();
  }, [revision]);
  useEffect(() => {
    if (!selected) return;
    const c = new AbortController();
    let timer: number | undefined;
    async function fetchStudy() {
      try {
        const s = await requestJson<Study>(
          "/discovery/" + encodeURIComponent(selected),
          { headers, signal: c.signal },
        );
        if (c.signal.aborted) return;
        setStudy(s);
        setCatalog((items) =>
          items.map((x) =>
            x.id === s.job_id ? { ...x, status: s.status } : x,
          ),
        );
        if (running(s.status)) timer = window.setTimeout(fetchStudy, 3000);
      } catch (e) {
        if (!c.signal.aborted) setError(String(e));
      }
    }
    void fetchStudy();
    return () => {
      c.abort();
      window.clearTimeout(timer);
    };
  }, [selected, revision]);
  async function action(kind: "start" | "cancel" | "resume") {
    setBusy(true);
    setError("");
    try {
      const x = await requestJson<{ id: string }>(
        "/discovery" +
          (kind === "start"
            ? ""
            : "/" + encodeURIComponent(selected) + "/" + kind),
        {
          method: "POST",
          headers,
          body:
            kind === "start"
              ? JSON.stringify({
                  ...plan,
                  ...(ai.ai?ai:{}),
                  markets,
                  ...(atlas?{atlas_ids:atlas.sources.map(s=>s.id),atlas_digest:atlas.digest}:{}),
                  coverage: plan.coverage / 100,
                  seed_rule: plan.seed_rule || null,
                })
              : undefined,
        },
      );
      setAI(old=>({...old,cloud_consent:false}));
      setSelected(x.id);
      setStudy(null);
      setRevision((v) => v + 1);
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  function input(
    key: Exclude<keyof typeof defaults, "name" | "seed_rule" | "dataset_id" | "explore_context">,
    label: string,
    min: number,
    max: number,
    step: string = "1",
  ) {
    const v = plan[key];
    return (
      <label className="form-label">
        {label}
        <input
          type="number"
          min={min}
          max={max}
          step={step}
          required
          value={Number.isNaN(v) ? "" : v}
          onChange={(e) => setPlan({ ...plan, [key]: e.target.valueAsNumber })}
        />
      </label>
    );
  }
  function seed(r: Entry) {
    setAI(localSettings);
    setAtlas(null);
    setMarkets(study?.inputs.plan.markets ?? []);
    setRules((old) =>
      old.some((x) => x.rule_id === r.rule_id)
        ? old
        : [{ rule_id: r.rule_id, label: r.rule.trigger }, ...old],
    );
    if (study)
      setPlan({
        ...Object.fromEntries(Object.keys(defaults).map(k=>[k,study.inputs.plan[k as keyof typeof defaults]])) as typeof defaults,
        coverage: study.inputs.plan.coverage * 100,
        seed_rule: r.rule_id,
        explore_context: false,
        name: r.rule.trigger + " follow-up",
      });
    document.getElementById("search-name")?.focus();
  }
  const ranked = (study?.rows || []).filter((r) => r.stage === "train");
  if (sort)
    ranked.sort(
      (a, b) =>
        Number(b.reason === "eligible") - Number(a.reason === "eligible") ||
        (b.score ?? -Infinity) - (a.score ?? -Infinity),
    );
  const shortlist=ranked.filter(r=>r.reason==="eligible");
  const later = study?.rows.filter((r) => r.stage !== "train") || [];
  return (
    <>
      <PageHeader
        eyebrow="RESEARCH WORKSPACE / DISCOVERY"
        title="Discovery Lab"
        description="Generate strategies, evolve candidates and test a frozen finalist against later dates."
        actions={
          <button
            className="button"
            onClick={() => {
              setError("");
              setRevision((v) => v + 1);
            }}
          >
            Refresh
          </button>
        }
      />
      <Atlas draft={atlas} change={d=>{
        setAtlas(d);
        if(d) setPlan({...plan,seed_rule:"",explore_context:false});
      }}/>
      <form
        className="panel research-chat studio"
        onSubmit={(e) => {
          e.preventDefault();
          if (!busy && !active) void action("start");
        }}
      >
        <div className="eyebrow">NEW CAMPAIGN · {ai.ai?"AI RESEARCH":"STANDARD"}</div>
        <fieldset disabled={busy}>
          <div className="studio-grid">
            <label className="form-label">
              Campaign name
              <input
                required
                maxLength={80}
                id="search-name"
                value={plan.name}
                onChange={(e) => setPlan({ ...plan, name: e.target.value })}
              />
            </label>
            <label className="form-label">
              Dataset
              <select
                required
                value={plan.dataset_id}
                onChange={(e) =>
                  {const fx=["GBPUSD","EURUSD"].includes(datasets.find(d=>d.dataset_id===e.target.value)?.symbol??"");
                   setMarkets([]);setPlan({ ...plan, dataset_id: e.target.value,spread_price:fx?0.00012:0.3,slippage_price:fx?0.00002:0.05,fee_per_fill_usd:fx?0:0.05 })}
                }
              >
                <option value="">Select M5 history</option>
                {datasets.map((d) => (
                  <option key={d.dataset_id} value={d.dataset_id}>
                    {d.symbol} · {d.dataset_id}
                  </option>
                ))}
              </select>
            </label>
            <label className="form-label">
              Starting rule
              <select
                disabled={!!atlas}
                value={plan.seed_rule}
                onChange={(e) =>
                  setPlan({ ...plan, seed_rule: e.target.value, explore_context: false })
                }
              >
                <option value="">{atlas?"Reviewed Atlas seed":"Generate from scratch"}</option>
                {rules.map((r) => (
                  <option key={r.rule_id} value={r.rule_id}>
                    {r.label} · {r.rule_id.slice(-6)}
                  </option>
                ))}
              </select>
            </label>
            {input("candidates", "Search trials", 4, 128)}
            {input("coverage", "Min. coverage per session (%)", 0, 100, "any")}
            {input("minutes", "Time budget (minutes)", 1, 720)}
            {input("seed", "Random seed", 0, 2147483647)}
          </div>
          {atlas && <p>{atlas.hypothesis} · Trial 1 uses the draft. Later trials explore variants.</p>}
          <ResearchAgent value={ai} change={value=>{setAI(value);if(value.ai)setMarkets([])}}/>
          {plan.dataset_id && !ai.ai && <details>
            <summary>Additional markets ({markets.length}) · shared cutoff, separate costs</summary>
            <p>Choose one history per additional symbol. Check each cost assumption. Every market must pass. Ranking uses the lowest score.</p>
            {datasets.filter(d=>d.symbol!==datasets.find(x=>x.dataset_id===plan.dataset_id)?.symbol).map(d=>{
              const m=markets.find(x=>x.dataset_id===d.dataset_id);
              return <div key={d.dataset_id}>
                <label><input type="checkbox" checked={!!m}
                  disabled={!m && markets.some(x=>datasets.find(y=>y.dataset_id===x.dataset_id)?.symbol===d.symbol)}
                  onChange={()=>setMarkets(m?markets.filter(x=>x!==m):[...markets,{dataset_id:d.dataset_id,spread_price:plan.spread_price,slippage_price:plan.slippage_price,fee_per_fill_usd:plan.fee_per_fill_usd}])}/>
                  {d.symbol} · {d.dataset_id}</label>
                {m && <div className="studio-grid">
                  {(["spread_price","slippage_price","fee_per_fill_usd"] as const).map(k=>
                    <label className="form-label" key={k}>{d.symbol} {k.replace(/_/g," ")}
                      <input required type="number" min={0} max={10000} step="any" value={Number.isNaN(m[k])?"":m[k]}
                        onChange={e=>setMarkets(markets.map(x=>x===m?{...m,[k]:e.target.valueAsNumber}:x))}/>
                    </label>)}
                </div>}
              </div>
            })}
          </details>}
          {!atlas && !plan.seed_rule && (
            <label className="study-caption">
              <input type="checkbox" checked={plan.explore_context ?? false}
                onChange={e => setPlan({...plan, explore_context: e.target.checked})} />
              Explore context filters, confirmations and managed exits
            </label>
          )}
          <details>
            <summary>
              Costs · {plan.spread_price} spread · {plan.slippage_price}{" "}
              slippage · USD {plan.fee_per_fill_usd} per fill
            </summary>
            <div className="studio-grid">
              {input("spread_price", "Spread (price)", 0, 10000, "any")}
              {input(
                "slippage_price",
                "Slippage per fill (price)",
                0,
                10000,
                "any",
              )}
              {input("fee_per_fill_usd", "Fee per fill (USD)", 0, 10000, "any")}
            </div>
          </details>
          <p className="study-caption">
            First 70% of primary UTC dates for search · last 30% for at most two
            finalist runs per market. Use exploratory history only. Set your own costs. The
            local API must stay running after you close the browser.
          </p>
          <button
            className="button button-primary"
            disabled={!plan.dataset_id || active || busy}
          >
            {active ? "Campaign active" : "Start discovery"}
          </button>
        </fieldset>
      </form>
      {error && (
        <p role="alert" className="negative">
          {error}
        </p>
      )}
      <section className="panel research-chat discovery-panel">
        <label className="form-label">
          Campaign history
          <select
            disabled={busy || !catalog.length}
            value={selected}
            onChange={(e) => {
              setStudy(null);
              setSelected(e.target.value);
            }}
          >
            {!catalog.length && <option>No campaigns yet</option>}
            {catalog.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name} · {c.status} · {c.id.slice(-6)}
              </option>
            ))}
          </select>
        </label>
        {study && (
          <>
            {study.inputs.atlas && <details><summary>Archived Atlas seed and evidence</summary><Evidence draft={study.inputs.atlas}/></details>}
            <div className="discovery-status">
              <div>
                <h2>
                  {study.inputs.plan.name} · {study.status}
                </h2>
                <div className="study-caption">
                  {study.inputs.context.fixture
                    ? "Synthetic rehearsal"
                    : study.inputs.context.instrument}{" "}
                  · {study.inputs.plan.dataset_id}
                  <br />
                  Later dates start {study.inputs.cut} ·{" "}
                  {study.inputs.train_bars} training bars ·{" "}
                  {study.inputs.later_bars} later bars
                </div>
              </div>
              {running(study.status) && (
                <button
                  disabled={busy || study.cancel_requested}
                  className="button"
                  onClick={() => void action("cancel")}
                >
                  {study.cancel_requested
                    ? "Stopping after trial"
                    : "Cancel campaign"}
                </button>
              )}
              {study.status === "interrupted" && (
                <button
                  disabled={busy || active}
                  className="button"
                  onClick={() => void action("resume")}
                >
                  Resume from checkpoint
                </button>
              )}
            </div>
            <progress value={study.progress} max={1} />
            <p role="status">
              {study.processed} trials recorded · {study.total} maximum ·{" "}
              {study.result?.outcome ||
                study.error ||
                study.checkpoint?.hypothesis ||
                study.status}
            </p>
            {study.inputs.plan.ai&&<div className="agent-box">
              <strong>AI research · {study.inputs.plan.provider}</strong>
              <p>USD {study.inputs.plan.capital} initial · USD {study.inputs.plan.risk_usd} risk · PF ≥ {study.inputs.plan.min_pf} · intrabar DD ≤ {study.inputs.plan.max_dd_pct}% · {study.inputs.plan.min_trades}+ trades per stage</p>
              {study.rows[0]?.agent?.profile&&<p>Training only · {study.rows[0].agent.profile.bars} bars · final 12/48 MA trend {study.rows[0].agent.profile.regime} · gross long/flat benchmark {study.rows[0].agent.profile.ma_gross_pct}%</p>}
              <small>MLflow run {study.rows[study.rows.length-1]?.agent?.tracking??"pending"} · SHAP contributions explain a model estimate, not future returns.</small>
            </div>}
            {study.error && <p role="alert">{study.error}</p>}
            <details>
              <summary>Campaign settings and screening criteria</summary>
              {study.inputs.plan.markets?.map(m=><p key={m.dataset_id}>{m.dataset_id} · spread {m.spread_price} · slippage {m.slippage_price} · fee {m.fee_per_fill_usd} USD</p>)}
              <p className="study-caption">
                Seed {study.inputs.plan.seed} · {study.inputs.plan.minutes}{" "}
                minutes · {pct(study.inputs.plan.coverage)} minimum per selected
                session · spread {study.inputs.plan.spread_price} · slippage{" "}
                {study.inputs.plan.slippage_price} · fee{" "}
                {study.inputs.plan.fee_per_fill_usd} USD. At least 30 trades
                across 20 traded dates. Training deducts another 50% of costs
                with fills held fixed. Score discounts adjusted R for day-level
                variation and the planned search count. It is a screening
                heuristic. A passing finalist gets separate later-date runs at
                normal and 1.5× costs. No automatic promotion or orders.
              </p>
            </details>
            {later.length > 0 && (
              <>
                <h2>Frozen finalist · later dates</h2>
                {rowsTable(later, seed)}
              </>
            )}
            <div className="discovery-status">
              <h2>Training leaderboard · {ranked.length} rules</h2>
              <button
                className="button button-compact"
                onClick={() => setSort(!sort)}
              >
                {sort ? "Show trial order" : "Rank by score"}
              </button>
            </div>
            <label className="study-caption"><input type="checkbox" checked={passedOnly}
              onChange={e=>setPassedOnly(e.target.checked)}/> Training shortlist only ({shortlist.length})</label>
            {!!study.inputs.plan.markets?.length && <p className="study-caption">
              Each row shows a failing market first, otherwise the weakest passing market.
              Score is the minimum across markets. Expand All markets for individual runs.
            </p>}
            {ranked.length > 0 && rowsTable(passedOnly?shortlist:ranked, seed)}
          </>
        )}
      </section>
    </>
  );
}
