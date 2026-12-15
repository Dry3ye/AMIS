import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { listResearchDatasets, requestJson } from "../api";
import type { DatasetSummary } from "../types";
import { PageHeader } from "../components/UI";
import "./PineLab.css";

type Input = { name: string; kind: string; default: number | string | boolean; minval?: number; maxval?: number; step?: number };
type Metrics = { trade_count: number; net_pnl: number; max_close_drawdown: number; rejected_orders: number; open_position: unknown; trades: { side: number; entry_time: string; exit_time: string; entry_price: number; exit_price: number; net_pnl: number; reason: string }[] };
type Report = { run_id: string; status: string; warnings: string[]; split: { training_bars: number; later_bars: number; later_start: string }; baseline_training: Metrics; baseline_later: Metrics; selected_later: Metrics; selected_overrides: Record<string, number>; exported_source: string; candidates: { overrides: Record<string, number>; training: Metrics }[] };
function suggestions(i: Input): string {
  if (!["int", "float"].includes(i.kind) || /risk|qty|quantity|capital|leverage|size|zoneFib/i.test(i.name)) return "";
  const value = Number(i.default);
  const step = i.kind === "int" ? Math.max(1, Math.round(Math.abs(value) * .2)) : Math.max(i.step ?? .001, Math.abs(value) * .2);
  return [...new Set([value - step, value, value + step].map((v) => Math.max(i.minval ?? -Infinity, Math.min(i.maxval ?? Infinity, Number((i.kind === "int" ? Math.round(v) : v).toFixed(6))))))].join(", ");
}
function call<T>(path: string, body?: unknown) {
  return requestJson<T>("/pine/" + path, { headers: { "X-AMIS-Research": "1", "Content-Type": "application/json" }, ...(body ? { method: "POST", body: JSON.stringify(body) } : {}) });
}
function download(name: string, text: string, type = "text/plain") {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const anchor = document.createElement("a"); anchor.href = url; anchor.download = name; anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export function PineLab() {
  const [source, setSource] = useState("");
  const [inputs, setInputs] = useState<Input[]>([]);
  const [data, setData] = useState<DatasetSummary[]>([]);
  const [dataset, setDataset] = useState("");
  const [search, setSearch] = useState<Record<string, string>>({});
  const [tick, setTick] = useState("0.01");
  const [point, setPoint] = useState("1");
  const [spread, setSpread] = useState("0");
  const [fee, setFee] = useState("0");
  const [count, setCount] = useState("8");
  const [minimum, setMinimum] = useState("30");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [report, setReport] = useState<Report | null>(null);
  const [history, setHistory] = useState<{ run_id: string; created_at: string }[]>([]);
  const revision = useRef(0);
  function edit(text: string) { revision.current++; setSource(text); setInputs([]); setSearch({}); setReport(null); setError(""); setNotice(""); }
  useEffect(() => {
    listResearchDatasets().then(setData).catch((e) => setError(String(e)));
    call<typeof history>("runs").then(setHistory).catch((e) => setError(String(e)));
  }, []);
  async function inspect() {
    const current = revision.current; setBusy(true); setError(""); setReport(null);
    try {
      const result = await call<{ inputs: Input[] }>("inspect", { source });
      if (current !== revision.current) return;
      setInputs(result.inputs); setNotice("Parsed successfully. Execution compatibility is checked during the run; TradingView parity is unverified.");
      setSearch(Object.fromEntries(result.inputs.filter((i) => ["int", "float"].includes(i.kind)).slice(0, 8).map((i) => [i.name, suggestions(i)])));
    } catch (e) { if (current === revision.current) setError(String(e)); }
    finally { setBusy(false); }
  }
  async function run() {
    setBusy(true); setError(""); setReport(null); setNotice("");
    try {
      const values = Object.fromEntries(Object.entries(search).filter(([, v]) => v.trim()).map(([name, text]) => {
        const numbers = text.split(",").map((v) => Number(v.trim()));
        if (text.split(",").some((v) => !v.trim()) || numbers.some((n) => !Number.isFinite(n))) throw new Error("Use comma-separated numbers for " + name);
        return [name, numbers];
      }));
      const result = await call<Report>("research", { source, dataset_id: dataset, tick_size: Number(tick), point_value: Number(point), spread_price: Number(spread), fee_per_fill: Number(fee), candidates: Number(count), minimum_trades: Number(minimum), search: values });
      setReport(result); setHistory(await call<typeof history>("runs"));
    } catch (e) { setError(String(e)); } finally { setBusy(false); }
  }
  const number = (v: number) => v.toLocaleString(undefined, { maximumFractionDigits: 2 });
  return <div className="pine-lab">
    <PageHeader eyebrow="PINE RESEARCH" title="Pine Lab" description="Paste Pine v6, test numeric input variations, export the complete script." />
    <p><Link to="/pine/research">Open the AMIS 1.0 Pine Research workbench</Link> for rule editing, background jobs and final-test comparisons.</p>
    <p className="pine-note">Experimental Pine subset. Supports MSG session/Fibonacci limit orders, persistent variables, conditions and selected indicators. Unsupported features stop execution. Results need comparison with TradingView.</p>
    <section className="card pine-section">
      <h2>1. Paste your strategy</h2>
      <div className="pine-actions">

        <label>Open .pine file <input type="file" accept=".pine,.txt" disabled={busy} onChange={async (e) => { const file = e.target.files?.[0]; if (file) edit(await file.text()); }} /></label>
      </div>
      <label htmlFor="pine-source">Pine source</label>
      <textarea id="pine-source" className="pine-code" value={source} disabled={busy} onChange={(e) => edit(e.target.value)} spellCheck={false} placeholder="//@version=6" />
      <button disabled={busy || !source.trim()} onClick={inspect}>Inspect script</button>
      {notice && <p role="status">{notice}</p>}
    </section>
    <section className="card pine-section">
      <h2>2. Choose real data and execution costs</h2>
      <p>Import history through <Link to="/data">Market Data</Link>. Use 10 or more UTC dates, up to 20,000 bars. The earliest 70% of dates select settings; the remaining dates check the selected candidate independently.</p>
      <div className="pine-fields">
        <label>Dataset<select value={dataset} disabled={busy} onChange={(e) => setDataset(e.target.value)}><option value="">Select imported history</option>{data.map((d) => <option key={d.dataset_id} value={d.dataset_id}>{d.dataset_id}</option>)}</select></label>
        <label>Tick size<input type="number" min="0.00000001" step="any" value={tick} disabled={busy} onChange={(e) => setTick(e.target.value)} /></label>
        <label>Value per price unit per contract<input type="number" min="0.00000001" step="any" value={point} disabled={busy} onChange={(e) => setPoint(e.target.value)} /></label>
        <label>Full spread (price units)<input type="number" min="0" step="any" value={spread} disabled={busy} onChange={(e) => setSpread(e.target.value)} /></label>
        <label>Extra fee per fill (account currency)<input type="number" min="0" step="any" value={fee} disabled={busy} onChange={(e) => setFee(e.target.value)} /></label>
        <label>Maximum candidates<input type="number" min="1" max="16" value={count} disabled={busy} onChange={(e) => setCount(e.target.value)} /></label>
        <label>Minimum training trades<input type="number" min="1" value={minimum} disabled={busy} onChange={(e) => setMinimum(e.target.value)} /></label>
      </div>
      <p>Confirm tick size and contract value against your TradingView symbol. Quote and account currency must match. Spread and extra fees are additional to costs declared in Pine.</p>
    </section>
    {inputs.length > 0 && <section className="card pine-section">
      <h2>3. Choose input variations</h2>
      <p>Enter comma-separated values, such as 1.5, 2, 2.5 for rr. Blank inputs retain their original defaults. This release tunes numeric inputs; it does not invent new strategy conditions. Keep risk and position sizing fixed.</p>
      <div className="pine-fields">{inputs.filter((i) => ["int", "float"].includes(i.kind)).map((i) => <label key={i.name}>{i.name} · default {String(i.default)}<input value={search[i.name] ?? ""} disabled={busy || /risk|qty|quantity|capital|leverage|size/i.test(i.name)} placeholder="Keep default" onChange={(e) => setSearch({ ...search, [i.name]: e.target.value })} /></label>)}</div>
      <button disabled={busy || !dataset} onClick={run}>{busy ? "Running research…" : "Backtest and improve inputs"}</button>
    </section>}
    {error && <p role="alert" className="pine-error">{error}</p>}
    {report && <section className="card pine-section">
      <h2>4. Review and export</h2>
      <p>{report.status === "training_candidate" ? "A candidate improved the training objective. Review the later-period results before using it." : "No qualifying improvement found. Export retains the baseline settings."}</p>
      <p>Later period begins {report.split.later_start}. {report.split.training_bars} training bars / {report.split.later_bars} later bars.</p>
      <div className="pine-table"><table><thead><tr><th>Period / version</th><th>Closed trades</th><th>Net P&amp;L</th><th>Close equity drawdown</th><th>Rejected orders</th></tr></thead><tbody>{[["Baseline training", report.baseline_training], ["Baseline later", report.baseline_later], ["Selected later", report.selected_later]].map(([label, metric]) => { const m = metric as Metrics; return <tr key={String(label)}><td>{String(label)}</td><td>{m.trade_count}</td><td>{number(m.net_pnl)}</td><td>{number(m.max_close_drawdown)}</td><td>{m.rejected_orders}</td></tr>; })}</tbody></table></div>
      {(report.selected_later.open_position || report.baseline_later.open_position) ? <p>There is an open position at the end of the later period. Closed P&amp;L excludes it.</p> : null}
      <p>Exported input changes: {JSON.stringify(report.selected_overrides)}</p>
      <div className="pine-actions"><button onClick={() => download("AMIS_Improved_Strategy.pine", report.exported_source)}>Download .pine</button><button onClick={async () => { try { await navigator.clipboard.writeText(report.exported_source); setNotice("Pine copied. Paste it into TradingView Pine Editor, save and add to chart."); } catch { setError("Clipboard unavailable. Download the .pine file instead."); } }}>Copy Pine</button><button onClick={() => download(report.run_id + ".json", JSON.stringify(report, null, 2), "application/json")}>Download research report</button></div>
      <label htmlFor="pine-export">Complete exported Pine v6</label><textarea id="pine-export" className="pine-code" readOnly value={report.exported_source} />
      <details><summary>Candidate results ({report.candidates.length})</summary><div className="pine-table"><table><thead><tr><th>Inputs</th><th>Training trades</th><th>Training net P&amp;L</th></tr></thead><tbody>{report.candidates.map((c, i) => <tr key={i}><td>{JSON.stringify(c.overrides)}</td><td>{c.training.trade_count}</td><td>{number(c.training.net_pnl)}</td></tr>)}</tbody></table></div></details>
      <details><summary>Selected later-period trades</summary><div className="pine-table"><table><thead><tr><th>Side</th><th>Entry</th><th>Exit</th><th>P&amp;L</th><th>Reason</th></tr></thead><tbody>{report.selected_later.trades.map((t, i) => <tr key={i}><td>{t.side === 1 ? "Long" : "Short"}</td><td>{t.entry_time} @ {number(t.entry_price)}</td><td>{t.exit_time} @ {number(t.exit_price)}</td><td>{number(t.net_pnl)}</td><td>{t.reason}</td></tr>)}</tbody></table></div></details>
      <ul>{report.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
    </section>}
    <section className="card pine-section"><h2>Saved research</h2>{history.length ? history.map((r) => <p key={r.run_id}><button disabled={busy} onClick={async () => { try { setReport(await call<Report>("runs/" + encodeURIComponent(r.run_id))); } catch (e) { setError(String(e)); } }}>{r.created_at} · {r.run_id.slice(0, 17)}</button></p>) : <p>No Pine research runs yet.</p>}</section>
  </div>;
}
