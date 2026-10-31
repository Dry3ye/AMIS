import { useEffect, useMemo, useState, type Dispatch, type ReactNode, type SetStateAction } from "react";
import { Activity, ArrowRight, ArrowUpRight, BarChart3, ChartNoAxesCombined, CircleDollarSign, Database, Gauge, Plus, RefreshCw, ShieldCheck } from "lucide-react";
import { Link } from "react-router-dom";
import { requestHealth, requestJson } from "../api";
import { dateTime, humanize, number, percent, signed, strategyName } from "../format";
import type { Health, JournalEntry, Run } from "../types";
import { OutcomeChart, TradeBars, WinRateRing } from "../components/Charts";
import { EmptyState, ErrorMessage, PageHeader, PanelHeader, StatusBadge } from "../components/UI";

interface Resource<T> { data: T | null; loading: boolean; error: string | null }
const pending = <T,>(): Resource<T> => ({ data: null, loading: true, error: null });

function loadResource<T>(
  load: (signal: AbortSignal) => Promise<T>,
  setResource: Dispatch<SetStateAction<Resource<T>>>,
  error: string,
) {
  const controller = new AbortController();
  let cancelled = false;
  const timeout = window.setTimeout(() => {
    controller.abort();
    if (!cancelled) setResource({ data: null, loading: false, error });
  }, 15_000);
  setResource(pending());
  load(controller.signal)
    .then((data) => { if (!controller.signal.aborted) setResource({ data, loading: false, error: null }); })
    .catch(() => { if (!controller.signal.aborted) setResource({ data: null, loading: false, error }); })
    .finally(() => window.clearTimeout(timeout));
  return () => { cancelled = true; window.clearTimeout(timeout); controller.abort(); };
}

function useDashboard() {
  const [health, setHealth] = useState<Resource<Health>>(pending);
  const [runs, setRuns] = useState<Resource<Run[]>>(pending);
  const [journal, setJournal] = useState<Resource<JournalEntry[]>>(pending);
  const [refreshCount, setRefreshCount] = useState(0);

  useEffect(() => {
    const cancel = [
      loadResource(requestHealth, setHealth, "Could not load system health. Check the backend and try again."),
      loadResource((signal) => requestJson<Run[]>("/runs?limit=100", { signal }), setRuns, "Could not load recent runs."),
      loadResource((signal) => requestJson<JournalEntry[]>("/journal/recent?limit=200", { signal }), setJournal, "Could not load journal results."),
    ];
    return () => cancel.forEach((stop) => stop());
  }, [refreshCount]);

  return { health, runs, journal, refresh: () => setRefreshCount((count) => count + 1) };
}

function MetricCard({ label, value, detail, icon, tone, loading }: {
  label: string; value: string; detail: string; icon: ReactNode; tone?: "positive" | "negative"; loading?: boolean;
}) {
  return <div className="metric-card">
    <div className="metric-top"><span>{label}</span><span className="metric-icon">{icon}</span></div>
    <div className={`metric-value${tone ? ` ${tone}` : ""}`}>{loading ? "—" : value}</div>
    <div className="metric-detail"><span className="metric-detail-dash" />{loading ? "Loading data" : detail}</div>
  </div>;
}

function HealthLine({ label, status, optional = false }: { label: string; status: string | undefined; optional?: boolean }) {
  const ready = status === "ready" || status === "ok";
  const missing = !status;
  return <div className="health-line">
    <span>{label}{optional && <small> OPTIONAL</small>}</span>
    <span className={`health-value ${missing ? "muted" : ready ? "good" : optional ? "muted" : "bad"}`}>
      <i className="status-dot" />{missing ? "Unknown" : humanize(status)}
    </span>
  </div>;
}

export function Overview() {
  const { health, runs, journal, refresh } = useDashboard();
  const summaries = useMemo(() => (journal.data ?? []).filter((entry) => entry.entry_type === "run_summary"), [journal.data]);
  const latest = summaries[0] ?? null;
  const chartSummaries = summaries.slice(0, 10).reverse();
  const trades = latest ? (journal.data ?? []).filter((entry) => entry.run_id === latest.run_id && entry.entry_type === "trade_review").reverse() : [];
  const completed = (runs.data ?? []).filter((run) => run.status === "completed").length;
  const latestPnl = latest?.total_pnl;
  const hasTrades = (latest?.total_trades ?? 0) > 0;
  const pnlTone = latestPnl != null ? (latestPnl >= 0 ? "positive" : "negative") : undefined;
  const isRefreshing = health.loading || runs.loading || journal.loading;

  return <>
    <PageHeader eyebrow="RESEARCH WORKSPACE / OVERVIEW" title="Research overview" description="Your strategy research, all in one place." actions={<>
      <button className="button button-secondary" type="button" onClick={refresh} aria-busy={isRefreshing}><RefreshCw size={15} aria-hidden="true" className={isRefreshing ? "spin" : ""} /> Refresh</button>
      <Link className="button button-primary" to="/backtest"><Plus size={16} aria-hidden="true" /> New backtest</Link>
    </>} />

    <div className="section-line"><span><i /> WORKSPACE SNAPSHOT <b>/ 01</b></span><span>RECORDED RESEARCH DATA</span></div>
    <div className="metrics-grid">
      <MetricCard label="RECENT RUNS" value={runs.data ? String(runs.data.length).padStart(2, "0") : "—"} detail={runs.data ? `${completed} completed · last 100 runs` : runs.error ? "Runs unavailable" : "No runs in view"} icon={<Activity size={17} aria-hidden="true" />} loading={runs.loading} />
      <MetricCard label="LATEST NET P&L" value={signed(latestPnl)} detail={latest ? "Units · latest journalled run" : journal.error ? "Journal unavailable" : "No journalled run yet"} tone={pnlTone} icon={<CircleDollarSign size={17} aria-hidden="true" />} loading={journal.loading} />
      <MetricCard label="WIN RATE" value={hasTrades ? percent(latest?.win_rate) : "—"} detail={latest?.total_trades != null ? `${latest.total_trades} closed trades · latest run` : "No trade data yet"} icon={<Gauge size={17} aria-hidden="true" />} loading={journal.loading} />
      <MetricCard label="MAX DRAWDOWN" value={number(latest?.max_drawdown)} detail={latest ? "Units · latest journalled run" : "No drawdown data yet"} icon={<ChartNoAxesCombined size={17} aria-hidden="true" />} loading={journal.loading} />
    </div>

    <div className="dashboard-grid">
      <section className="panel performance-panel">
        <PanelHeader eyebrow="PERFORMANCE / 01" title="Run outcomes" action={<span className="panel-tag"><span className="status-dot" /> JOURNALLED RUNS</span>} />
        <div className="chart-summary">
          <div><span className="data-label">LATEST NET P&L <span> / UNITS</span></span><div className={`chart-big-value ${pnlTone ?? ""}`}>{journal.loading ? "—" : signed(latestPnl)}</div></div>
          <div className="chart-summary-note"><i className="legend-dot positive" /> Net P&L <span>·</span> per recorded run</div>
        </div>
        {journal.error ? <ErrorMessage>{journal.error}</ErrorMessage> : journal.loading ? <div className="chart-placeholder">Loading run outcomes…</div> : <OutcomeChart summaries={chartSummaries} />}
        <div className="chart-foot"><span>OLDEST <ArrowRight size={12} aria-hidden="true" /> NEWEST</span><span>UP TO 10 JOURNALLED RUNS</span></div>
        {chartSummaries.length > 0 && <details className="chart-values"><summary>View run values</summary><ul>
          {chartSummaries.map((item) => <li key={item.entry_id}><span>{item.run_id}</span><strong className={(item.total_pnl ?? 0) >= 0 ? "positive" : "negative"}>{signed(item.total_pnl)}</strong></li>)}
        </ul></details>}
      </section>

      <section className="panel win-panel">
        <PanelHeader eyebrow="PERFORMANCE / 02" title="Trade breakdown" action={<BarChart3 size={17} className="subtle-icon" aria-hidden="true" />} />
        <p className="panel-subtitle">Latest journalled run</p>
        {journal.error ? <ErrorMessage>{journal.error}</ErrorMessage> : journal.loading ? <div className="ring-loading">Loading trade data…</div> : <WinRateRing summary={latest} />}
        <div className="performance-facts">
          <div><span>Profit factor</span><strong>{hasTrades ? number(latest?.profit_factor) : "—"}</strong></div>
          <div><span>Sharpe ratio</span><strong>{hasTrades ? number(latest?.sharpe) : "—"}</strong></div>
          <div><span>Expectancy <small>/ units</small></span><strong>{hasTrades ? signed(latest?.expectancy) : "—"}</strong></div>
        </div>
      </section>

      <section className="panel runs-panel">
        <PanelHeader eyebrow="ACTIVITY / 01" title="Recent runs" action={<Link className="panel-link" to="/runs">View all <ArrowUpRight size={14} aria-hidden="true" /></Link>} />
        {runs.error ? <ErrorMessage>{runs.error}</ErrorMessage> : runs.loading ? <div className="table-message">Loading recent runs…</div> : !runs.data?.length ? <EmptyState title="No runs recorded" description="Your completed research runs will be listed here." action={{ label: "Start a backtest", to: "/backtest" }} /> :
          <div className="table-scroll"><table className="data-table"><thead><tr><th>RUN ID</th><th>STRATEGY</th><th>STARTED</th><th>FILLS</th><th>STATUS</th><th aria-label="Open run" /></tr></thead><tbody>
            {runs.data.slice(0, 5).map((run) => <tr key={run.run_id}>
              <td><Link className="table-id" to={`/runs?run=${encodeURIComponent(run.run_id)}`}>{run.run_id}</Link></td>
              <td>{strategyName(run.strategy)}</td><td>{dateTime(run.started_at)}</td><td>{typeof run.metadata?.fills === "number" ? run.metadata.fills : "—"}</td><td><StatusBadge status={run.status} /></td>
              <td><Link className="row-arrow" aria-label={`Open ${run.run_id}`} to={`/runs?run=${encodeURIComponent(run.run_id)}`}><ArrowUpRight size={15} aria-hidden="true" /></Link></td>
            </tr>)}
          </tbody></table></div>}
      </section>

      <section className="panel health-panel">
        <PanelHeader eyebrow="SYSTEM / 01" title="System health" action={<ShieldCheck size={17} className="subtle-icon" aria-hidden="true" />} />
        <p className="panel-subtitle">Readiness at the last check</p>
        {health.error ? <ErrorMessage>{health.error}</ErrorMessage> : health.loading ? <div className="table-message">Checking system health…</div> : <div className="health-list">
          <HealthLine label="Core readiness" status={health.data?.status} />
          <HealthLine label="Database" status={health.data?.checks?.database?.status} />
          <HealthLine label="Migrations" status={health.data?.checks?.migrations?.status} />
          <HealthLine label="LM Studio" status={health.data?.checks?.lm_studio?.status} optional />
        </div>}
        <div className="health-footer"><span><Database size={14} aria-hidden="true" /> LOCAL-FIRST STORAGE</span><Link to="/settings">Details <ArrowUpRight size={13} aria-hidden="true" /></Link></div>
      </section>

      <section className="panel trade-panel">
        <PanelHeader eyebrow="JOURNAL / 01" title="Recent trade results" action={<Link className="panel-link" to="/journal">Open journal <ArrowUpRight size={14} aria-hidden="true" /></Link>} />
        <div className="trade-panel-content">
          <div className="trade-copy"><div className="data-label">LATEST JOURNALLED RUN</div><strong>{latest ? latest.run_id : "—"}</strong><p>Individual trade P&L, shown in journal order. Values are research units, not account balance.</p></div>
          <div className="trade-chart-wrap"><div className="mini-chart-heading"><span>TRADE P&L / UNITS</span><span><i className="legend-dot positive" /> POSITIVE <i className="legend-dot negative" /> OTHER</span></div>{journal.error ? <ErrorMessage>{journal.error}</ErrorMessage> : journal.loading ? <div className="chart-placeholder">Loading trade data…</div> : <TradeBars trades={trades} />}</div>
        </div>
      </section>
    </div>
    <div className="dashboard-footer"><span><span className="status-dot" /> RESEARCH ENVIRONMENT <b>·</b> NOT LIVE TRADING</span><span>JOURNAL SAMPLE: UP TO 200 ENTRIES</span></div>
  </>;
}
