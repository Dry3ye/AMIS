import { useEffect, useState } from "react";
import { ArrowUpRight, History } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { requestJson } from "../api";
import { dateTime, strategyName } from "../format";
import type { Run, RunDetail } from "../types";
import { EmptyState, ErrorMessage, PageHeader, PanelHeader, StatusBadge } from "../components/UI";

export function Runs() {
  const [params] = useSearchParams();
  const selectedId = params.get("run");
  const [runs, setRuns] = useState<Run[] | null>(null);
  const [runError, setRunError] = useState("");
  const [selected, setSelected] = useState<RunDetail | null>(null);
  const [detailError, setDetailError] = useState("");
  const [detailLoading, setDetailLoading] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    requestJson<Run[]>("/runs?limit=100", { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) setRuns(data); })
      .catch(() => { if (!controller.signal.aborted) setRunError("Could not load run history. Check the backend and try again."); });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    setSelected(null);
    setDetailError("");
    if (!selectedId) { setDetailLoading(false); return; }
    const controller = new AbortController();
    setDetailLoading(true);
    requestJson<RunDetail>(`/runs/${encodeURIComponent(selectedId)}`, { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) setSelected(data); })
      .catch((error: Error) => { if (!controller.signal.aborted) setDetailError(error.message); })
      .finally(() => { if (!controller.signal.aborted) setDetailLoading(false); });
    return () => controller.abort();
  }, [selectedId]);

  return <>
    <PageHeader eyebrow="RESEARCH WORKSPACE / RUN HISTORY" title="Run history" description="Explore the experiments and events you’ve recorded." actions={<Link className="button button-primary" to="/studio">New backtest <ArrowUpRight size={15} aria-hidden="true" /></Link>} />
    <div className="section-line"><span><i /> RECORDED ACTIVITY <b>/ 01</b></span><span>LAST 100 RUNS</span></div>
    <div className="content-grid runs-layout">
      <section className="panel run-list-panel">
        <PanelHeader eyebrow="RUN HISTORY / 01" title="All runs" action={<History size={18} className="subtle-icon" aria-hidden="true" />} />
        {runError ? <ErrorMessage>{runError}</ErrorMessage> : !runs ? <div className="table-message">Loading runs…</div> : !runs.length ? <EmptyState title="No runs recorded" description="Launch a backtest to create your first research run." action={{ label: "Run a backtest", to: "/backtest" }} /> :
          <div className="table-scroll"><table className="data-table"><thead><tr><th>RUN ID</th><th>STRATEGY</th><th>STARTED</th><th>STATUS</th><th aria-label="Open run" /></tr></thead><tbody>
            {runs.map((run) => <tr key={run.run_id} className={run.run_id === selectedId ? "selected-row" : ""}>
              <td><Link className="table-id" to={`/runs?run=${encodeURIComponent(run.run_id)}`}>{run.run_id}</Link></td>
              <td>{strategyName(run.strategy)}{run.strategy.startsWith("strat.studio")&&run.status!=="failed"&&<><br/><Link className="inline-link" to={"/results/"+encodeURIComponent(run.run_id)}>Chart · {String(run.metadata?.instrument_id??"M5")}</Link></>}</td><td>{dateTime(run.started_at)}</td><td><StatusBadge status={run.status} /></td>
              <td><Link className="row-arrow" aria-label={`Open ${run.run_id}`} to={`/runs?run=${encodeURIComponent(run.run_id)}`}><ArrowUpRight size={15} aria-hidden="true" /></Link></td>
            </tr>)}
          </tbody></table></div>}
      </section>
      <section className="panel run-detail-panel">
        <PanelHeader eyebrow="RUN INSPECTOR / 02" title="Run detail" />
        {!selectedId ? <EmptyState title="Select a run" description="Choose a run from the table to inspect its details and recorded events." /> : detailLoading ? <div className="table-message">Loading run detail…</div> : detailError ? <ErrorMessage>{detailError}</ErrorMessage> : selected && <>
          {selected.strategy?.startsWith("strat.studio") && <Link className="button button-primary" to={"/results/"+encodeURIComponent(selected.run_id)}>Inspect backtest</Link>}
          <div className="detail-identity"><span className="data-label">RUN ID</span><strong>{selected.run_id}</strong><StatusBadge status={selected.status} /></div>
          <div className="brief-list detail-list">
            <div><span>STRATEGY</span><strong>{strategyName(selected.strategy)}</strong></div>
            <div><span>TYPE</span><strong>{selected.run_type}</strong></div>
            <div><span>STARTED</span><strong>{dateTime(selected.started_at)}</strong></div>
            <div><span>DATASET</span><strong>{selected.dataset_id ?? "Not recorded"}</strong></div>
            <div><span>EVENTS</span><strong>{selected.events.length}</strong></div>
          </div>
          <Link className="button button-secondary detail-journal-link" to={`/journal?run=${encodeURIComponent(selected.run_id)}`}>Open journal <ArrowUpRight size={14} aria-hidden="true" /></Link>
        </>}
      </section>
    </div>
    {selected && <section className="panel events-panel">
      <PanelHeader eyebrow="EVENT STREAM / 03" title="Recorded events" action={<span className="panel-tag">FIRST {Math.min(20, selected.events.length)} OF {selected.events.length}</span>} />
      <p className="panel-description">The first 20 events are shown in recorded order. Backtest event times use the simulation clock.</p>
      {!selected.events.length ? <EmptyState title="No events recorded" description="This run has no persisted events." /> : <div className="table-scroll"><table className="data-table"><thead><tr><th>NO.</th><th>EVENT TYPE</th><th>AGGREGATE</th><th>SIMULATION TIME</th><th>PAYLOAD</th></tr></thead><tbody>
        {selected.events.slice(0, 20).map((event, index) => <tr key={event.event_id}><td>{String(index + 1).padStart(2, "0")}</td><td className="table-id">{event.event_type}</td><td>{event.aggregate_id}</td><td>{event.occurred_at}</td><td><details><summary>Inspect</summary><pre className="json-block">{JSON.stringify(event.payload, null, 2)}</pre></details></td></tr>)}
      </tbody></table></div>}
    </section>}
  </>;
}
