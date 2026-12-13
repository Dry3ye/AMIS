import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { listResearchDatasets, requestJson } from "../api";
import type { DatasetSummary } from "../types";
import { PageHeader, ErrorMessage } from "../components/UI";
import "./Intelligence.css";

type Evidence = {
  change?: Record<string, number> | null; run_id: string; model: string; trade_count: number; target_r: string;
  expectancy_usd: number | null; expectancy_r: number | null; net_pnl: number;
  profit_factor: number | null; coverage: number | null; is_fixture: boolean;
  max_closed_drawdown: number; status: string;
};
type Turn = {id: number; status: string; prompt: string; reply: string; evidence: Evidence[]};
const headers = {"X-AMIS-Research": "1", "Content-Type": "application/json"};
const fmt = (v: number | null) => v == null ? "—" : v.toFixed(3);
const storage = "amis.research.session";
function fresh() {
  return {thread: crypto.randomUUID(), provider: "offline", dataset: ""};
}
function initial(): ReturnType<typeof fresh> {
  try {return JSON.parse(localStorage.getItem(storage) || "null") ?? fresh();}
  catch {return fresh();}
}

function Results({rows}: {rows: Evidence[]}) {
  if (!rows.length) return null;
  return <>
    <p className="study-caption">{rows.some(r => r.is_fixture) ? "Synthetic fixture" : "Imported history"} · Exploratory results · Select a model to inspect its ledger</p>
    <div className="table-scroll"><table className="data-table">
      <thead><tr>{["Model", "Target", "Trades", "Net USD", "USD / trade", "R / trade", "PF", "Max DD USD", "Coverage"].map(h => <th key={h}>{h}</th>)}</tr></thead>
      <tbody>{rows.map(r => <tr key={r.run_id}>
        <td><Link className="inline-link" to={"/session-lab?run=" + encodeURIComponent(r.run_id)}>{r.model.replace(/_/g, " ")}</Link>{r.change && <div>{Object.entries(r.change).map(([key,v])=>key+" = "+v).join(", ")}</div>}<br/>{r.run_id} · {r.status}</td>
        <td>{r.target_r}R</td><td>{r.trade_count}</td>
        <td>{fmt(r.net_pnl)}</td><td>{fmt(r.expectancy_usd)}</td><td>{fmt(r.expectancy_r)}</td>
        <td>{fmt(r.profit_factor)}</td><td>{fmt(r.max_closed_drawdown)}</td>
        <td>{r.coverage == null ? "—" : (100*r.coverage).toFixed(1)+"%"}</td>
      </tr>)}</tbody>
    </table></div>
  </>;
}

export function Intelligence() {
  const [session, setSession] = useState(initial);
  const [providers, setProviders] = useState(["offline"]);
  const [data, setData] = useState<DatasetSummary[]>([]);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [prompt, setPrompt] = useState("Compare all three models against Auto. Which result deserves further testing?");
  const [model, setModel] = useState("all");
  const [prices, setPrices] = useState(["0.30","0.05","0.05"]);
  const [target, setTarget] = useState("1.5");
  const [consent, setConsent] = useState(false);
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const {thread, provider, dataset} = session;
  const endpoint = "/intelligence/threads/" + thread;
  const active = turns.find(t => ["queued","running"].includes(t.status));
  const busy = Boolean(active) || sending;
  useEffect(() => {localStorage.setItem(storage, JSON.stringify(session));}, [session]);
  useEffect(() => {
    const c = new AbortController();
    Promise.all([requestJson<string[]>("/intelligence/providers", {headers, signal:c.signal}), listResearchDatasets(c.signal)])
      .then(([p,d])=>{setProviders(p);setData(d);})
      .catch(e=>{if(!c.signal.aborted) setError(e.message);});
    return () => c.abort();
  }, []);
  useEffect(() => {
    const c = new AbortController();
    let timer: number | undefined;
    async function poll() {
      try {
        const rows = await requestJson<Turn[]>(endpoint,{headers,signal:c.signal});
        if (c.signal.aborted) return;
        setTurns(rows);
        if (rows.some(t=>["queued","running"].includes(t.status))) timer=window.setTimeout(poll,1200);
      } catch (e) {if(!c.signal.aborted) setError((e as Error).message);}
    }
    void poll();
    return () => {c.abort(); window.clearTimeout(timer);};
  }, [endpoint, refresh]);
  function reset(next = {...session,thread:crypto.randomUUID()}) {
    setConsent(false);setTurns([]);setSession(next);setError("");
  }
  async function act(cancel=false) {
    setSending(true);setError("");
    try {
      await requestJson(endpoint+(cancel && active ? "/"+active.id+"/cancel" : ""), {
        headers, method:"POST", body:cancel ? undefined : JSON.stringify({
          provider, prompt, target_r:target, model, spread_price:Number(prices[0]), slippage_price:Number(prices[1]), fee_per_fill_usd:Number(prices[2]), dataset_id:dataset || null, cloud_consent:consent
        })
      });
      if (!cancel) setPrompt("");
      setRefresh(v=>v+1);
    } catch(e) {setError((e as Error).message);}
    finally {setSending(false);}
  }
  return <>
    <PageHeader eyebrow="RESEARCH WORKSPACE / INTELLIGENCE" title="Intelligence"
      description="Run bounded five-minute studies. No broker orders or live execution."
      actions={<button disabled={busy} className="button" onClick={()=>reset()}>New study</button>}/>
    <section className="panel research-chat">
      <div className="study-controls">
        <label className="form-label">Provider<select disabled={busy} value={provider}
          onChange={e=>reset({...fresh(),dataset,provider:e.target.value})}>
          {providers.map(p=><option key={p} value={p}>{p==="offline"?"Offline · no AI":p}</option>)}</select></label>
        <label className="form-label">Data<select disabled={busy} value={dataset}
          onChange={e=>reset({...fresh(),provider,dataset:e.target.value})}>
          <option value="">XAUUSD · synthetic fixture</option>
          {data.filter(d=>["5m","m5"].includes(d.timeframe.toLowerCase())).map(d=><option key={d.dataset_id} value={d.dataset_id}>{d.symbol} · {d.dataset_id}</option>)}
        </select></label>
        <label className="form-label">Models<select disabled={busy} value={model} onChange={e=>setModel(e.target.value)}>
          {["all","auto","opening_break","trend_pullback","sweep_reclaim"].map(m=><option value={m} key={m}>{m.replace(/_/g," ")}</option>)}
        </select></label>
        <label className="form-label">Default target<select disabled={busy} value={target} onChange={e=>setTarget(e.target.value)}>
          {["1","1.5","2","2.5"].map(r=><option value={r} key={r}>{r}R</option>)}
        </select></label>
      </div>
      <details className="study-caption">
        <summary>Cost assumptions · {prices[0]} spread · {prices[1]} slippage · ${prices[2]} per fill</summary>
        <p>Demo assumptions only. Replace with your feed’s costs. Next-open simulation, fixed one unit.</p>
        <div className="study-controls">{["Spread (price)", "Slippage per fill (price)", "Fee per fill (USD)"].map((label,i)=>
          <label key={label} className="form-label">{label}<input disabled={busy} type="number" min="0" step="any" value={prices[i]}
             onChange={e=>setPrices(prices.map((v,k)=>k===i?e.target.value:v))}/></label>)}</div>
      </details>
      <p className="study-caption">{provider==="offline" ? "Offline runs your selected models at a fixed target. Text is saved as a note. Configure Ollama or OpenAI on the server for AI chat." : "The assistant may run up to four model and target combinations per question. Check the run ledger before accepting its interpretation."}</p>
      {provider==="openai" && <label><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/> Allow paid OpenAI calls with this question, recent thread history and summary metrics.</label>}
      <textarea aria-label="Research question" maxLength={1800} disabled={busy} value={prompt} placeholder="Describe the study…" onChange={e=>setPrompt(e.target.value)}/>
      {busy ? <button className="button" disabled={!active||sending} onClick={()=>act(true)}>Cancel study</button> :
        <button className="button button-primary" disabled={prices.some(p=>!p || Number(p)<0 || Number(p)>10000) || !prompt.trim() || (provider==="openai" && !consent)} onClick={()=>act()}>{provider==="offline"?"Run comparison":"Ask assistant"}</button>}
      {error && <ErrorMessage>{error}</ErrorMessage>}
    </section>
    <div aria-live="polite">{[...turns].reverse().map(t=><section className="panel research-chat" key={t.id}>
      <div className="eyebrow">Study {t.id} · {t.status}</div>
      <h2>{t.prompt}</h2><p className="study-answer">{t.reply}</p>
      <Results rows={t.evidence}/>
    </section>)}</div>
  </>;
}
