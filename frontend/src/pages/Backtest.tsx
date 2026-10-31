import { useState, type FormEvent } from "react";
import { ArrowRight, ArrowUpRight, FlaskConical, Play, ShieldCheck } from "lucide-react";
import { Link } from "react-router-dom";
import { requestJson } from "../api";
import { number, percent, signed } from "../format";
import type { BacktestResult } from "../types";
import { ErrorMessage, PageHeader, PanelHeader } from "../components/UI";

export function Backtest() {
  const [strategy, setStrategy] = useState("strat.statarb.pairs");
  const [seed, setSeed] = useState("42");
  const [flatBars, setFlatBars] = useState("180");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<BacktestResult | null>(null);
  const [error, setError] = useState("");

  async function run(event: FormEvent) {
    event.preventDefault();
    setLoading(true);
    setError("");
    setResult(null);
    try {
      const data = await requestJson<BacktestResult>("/backtest", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ strategy, seed: Number(seed), n_flat: Number(flatBars) }),
      });
      setResult(data);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not run the backtest.");
    } finally {
      setLoading(false);
    }
  }

  return <>
    <PageHeader eyebrow="RESEARCH WORKSPACE / BACKTEST" title="Run Backtest" description="Put a strategy to the test in a controlled research environment." />
    <div className="section-line"><span><i /> EXPERIMENT SETUP <b>/ 01</b></span><span>SIMULATED DATA ONLY</span></div>
    <div className="content-grid two-column">
      <section className="panel form-panel">
        <PanelHeader eyebrow="BACKTEST LAB / 01" title="Configure your run" action={<FlaskConical size={18} className="subtle-icon" aria-hidden="true" />} />
        <p className="panel-description">Choose the inputs for a deterministic pairs backtest. Results are saved to your run history and journal.</p>
        <form onSubmit={run} className="form-stack">
          <label className="form-label">STRATEGY
            <select value={strategy} onChange={(event) => setStrategy(event.target.value)}>
              <option value="strat.statarb.pairs">Statistical arbitrage / pairs</option>
            </select>
          </label>
          <div className="form-row">
            <label className="form-label">SEED
              <input type="number" min="0" max="2147483647" step="1" required value={seed} onChange={(event) => setSeed(event.target.value)} />
              <small>Accepted for compatibility; the current synthetic series is independent of seed.</small>
            </label>
            <label className="form-label">FLAT BARS
              <input type="number" min="10" max="50000" step="1" required value={flatBars} onChange={(event) => setFlatBars(event.target.value)} />
              <small>Number of bars before the simulated signal.</small>
            </label>
          </div>
          {error && <ErrorMessage>{error}</ErrorMessage>}
          <div className="form-actions"><button className="button button-primary" type="submit" disabled={loading}><Play size={15} fill="currentColor" aria-hidden="true" />{loading ? "Running…" : "Run Backtest"}</button><span>RESULTS ARE PERSISTED</span></div>
        </form>
      </section>
      <section className="panel brief-panel">
        <PanelHeader eyebrow="BEFORE YOU RUN" title="Research, not execution" action={<ShieldCheck size={18} className="subtle-icon" aria-hidden="true" />} />
        <p className="panel-description">This environment uses a deterministic synthetic series. It does not submit orders to a broker or use live market data.</p>
        <div className="brief-list">
          <div><span>DATA SOURCE</span><strong>Synthetic pairs</strong></div>
          <div><span>DEFAULT INSTRUMENTS</span><strong>XAUUSD / XAGUSD</strong></div>
          <div><span>OUTPUT</span><strong>Run, events & journal</strong></div>
          <div><span>EXECUTION</span><strong>Simulated</strong></div>
        </div>
        <div className="research-note"><span className="status-dot" /> RESEARCH ENVIRONMENT <ArrowRight size={14} aria-hidden="true" /></div>
      </section>
    </div>
    {result && <section className="panel result-panel" aria-live="polite">
      <PanelHeader eyebrow="EXPERIMENT COMPLETE" title="Backtest result" action={<Link className="panel-link" to={`/runs?run=${encodeURIComponent(result.run_id)}`}>View run <ArrowUpRight size={14} aria-hidden="true" /></Link>} />
      <p className="result-run-id">Run ID: {result.run_id}</p>
      <div className="result-grid">
        <div><span>NET P&L / UNITS</span><strong className={(result.metrics?.total_pnl ?? 0) >= 0 ? "positive" : "negative"}>{signed(result.metrics?.total_pnl)}</strong></div>
        <div><span>WIN RATE</span><strong>{(result.metrics?.trade_count ?? 0) > 0 ? percent(result.metrics?.win_rate) : "—"}</strong></div>
        <div><span>TRADES</span><strong>{number(result.metrics?.trade_count, 0)}</strong></div>
        <div><span>SHARPE RATIO</span><strong>{number(result.metrics?.sharpe)}</strong></div>
        <div><span>BARS / FILLS</span><strong>{result.bars} / {result.fills}</strong></div>
      </div>
    </section>}
  </>;
}
