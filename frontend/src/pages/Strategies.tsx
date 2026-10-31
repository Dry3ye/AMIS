import { useEffect, useState } from "react";
import { ArrowUpRight, Layers3 } from "lucide-react";
import { Link } from "react-router-dom";
import { requestJson } from "../api";
import { humanize, strategyName } from "../format";
import type { Strategy } from "../types";
import { EmptyState, ErrorMessage, PageHeader, PanelHeader } from "../components/UI";

function displayValue(value: unknown): string {
  if (Array.isArray(value)) return value.map((part) => Array.isArray(part) ? part.join(" / ") : String(part)).join(", ");
  if (value === null || value === undefined) return "—";
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}

export function Strategies() {
  const [strategies, setStrategies] = useState<Strategy[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    requestJson<Strategy[]>("/strategies", { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) setStrategies(data); })
      .catch(() => { if (!controller.signal.aborted) setError("Could not load strategies. Check the backend and try again."); });
    return () => controller.abort();
  }, []);

  return <>
    <PageHeader eyebrow="RESEARCH WORKSPACE / STRATEGIES" title="Strategies" description="Explore the models available in your research workspace." actions={<Link className="button button-primary" to="/backtest">Run a backtest <ArrowUpRight size={15} aria-hidden="true" /></Link>} />
    <div className="section-line"><span><i /> STRATEGY LIBRARY <b>/ 01</b></span><span>REGISTERED MODELS</span></div>
    {error ? <ErrorMessage>{error}</ErrorMessage> : !strategies ? <div className="panel table-message">Loading strategies…</div> : !strategies.length ? <div className="panel"><EmptyState title="No strategies registered" description="Available strategies will appear here." /></div> :
      <div className="strategy-grid">{strategies.map((strategy) => <section className="panel strategy-panel" key={strategy.name}>
        <PanelHeader eyebrow={`STRATEGY / V${strategy.version}`} title={strategyName(strategy.name)} action={<Layers3 size={18} className="subtle-icon" aria-hidden="true" />} />
        <p className="strategy-id">{strategy.name}</p><p className="panel-description">{strategy.description}</p>
        <div className="parameter-heading">DEFAULT PARAMETERS</div><div className="parameter-grid">
          {Object.entries(strategy.parameters).map(([key, value]) => <div key={key}><span>{humanize(key)}</span><strong>{displayValue(value)}</strong></div>)}
        </div>
        <div className="strategy-footer"><span><i className="status-dot" /> AVAILABLE FOR RESEARCH</span><Link className="panel-link" to="/backtest">Configure run <ArrowUpRight size={14} aria-hidden="true" /></Link></div>
      </section>)}</div>}
  </>;
}
