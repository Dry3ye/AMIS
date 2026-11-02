import { useEffect, useRef, useState, type FormEvent } from "react";
import { Database, Plus } from "lucide-react";
import { requestJson } from "../api";
import { dateTime, number } from "../format";
import type { Dataset } from "../types";
import { EmptyState, ErrorMessage, PageHeader, PanelHeader } from "../components/UI";

const emptyForm = { dataset_id: "", symbol: "", timeframe: "", source: "", rows: "0" };

export function Datasets() {
  const [datasets, setDatasets] = useState<Dataset[] | null>(null);
  const [form, setForm] = useState(emptyForm);
  const [error, setError] = useState("");
  const [formError, setFormError] = useState("");
  const [message, setMessage] = useState("");
  const [saving, setSaving] = useState(false);
  const revision = useRef(0);

  useEffect(() => {
    const controller = new AbortController();
    const requestRevision = revision.current;
    requestJson<Dataset[]>("/datasets", { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted && revision.current === requestRevision) setDatasets(data); })
      .catch(() => { if (!controller.signal.aborted && revision.current === requestRevision) setError("Could not load datasets. Check the backend and try again."); });
    return () => controller.abort();
  }, []);

  async function register(event: FormEvent) {
    event.preventDefault();
    setFormError(""); setMessage(""); setSaving(true);
    try {
      const result = await requestJson<Dataset>("/datasets", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...form, rows: Number(form.rows) }),
      });
      revision.current += 1; // Ignore a stale initial list that arrives after registration.
      setForm(emptyForm);
      setMessage(`Registered ${result.dataset_id}.`);
      try {
        setDatasets(await requestJson<Dataset[]>("/datasets"));
        setError("");
      } catch {
        setError("Dataset registered, but the list could not be refreshed.");
      }
    } catch (failure) {
      setFormError(failure instanceof Error ? failure.message : "Could not register the dataset.");
    } finally { setSaving(false); }
  }

  return <>
    <PageHeader eyebrow="RESEARCH WORKSPACE / DATASETS" title="Datasets" description="Keep a registry of the data used in your research." />
    <div className="section-line"><span><i /> DATA REGISTRY <b>/ 01</b></span><span>METADATA ONLY</span></div>
    <div className="content-grid datasets-layout">
      <section className="panel dataset-list-panel">
        <PanelHeader eyebrow="DATASETS / 01" title="Registered datasets" action={<Database size={18} className="subtle-icon" aria-hidden="true" />} />
        <p className="panel-description">The registry stores metadata only. Market-data ingestion is not yet implemented.</p>
        {error ? <ErrorMessage>{error}</ErrorMessage> : !datasets ? <div className="table-message">Loading datasets…</div> : !datasets.length ? <EmptyState title="No datasets registered" description="Add a dataset’s metadata using the form alongside." /> :
          <div className="table-scroll"><table className="data-table"><thead><tr><th>DATASET ID</th><th>SYMBOL</th><th>TIMEFRAME</th><th>SOURCE</th><th>ROWS</th><th>REGISTERED</th></tr></thead><tbody>
            {datasets.map((dataset) => <tr key={dataset.dataset_id}><td className="table-id">{dataset.dataset_id}</td><td>{dataset.symbol}</td><td>{dataset.timeframe}</td><td>{dataset.source}</td><td>{number(dataset.rows, 0)}</td><td>{dateTime(dataset.registered_at)}</td></tr>)}
          </tbody></table></div>}
      </section>
      <section className="panel form-panel dataset-form-panel">
        <PanelHeader eyebrow="DATASETS / 02" title="Register a dataset" />
        <form onSubmit={register} className="form-stack compact-form">
          <label className="form-label">DATASET ID<input required maxLength={128} value={form.dataset_id} onChange={(event) => setForm({ ...form, dataset_id: event.target.value })} placeholder="e.g. ds.gold.1" /></label>
          <div className="form-row"><label className="form-label">SYMBOL<input required maxLength={32} value={form.symbol} onChange={(event) => setForm({ ...form, symbol: event.target.value })} placeholder="XAUUSD" /></label>
            <label className="form-label">TIMEFRAME<input required maxLength={16} value={form.timeframe} onChange={(event) => setForm({ ...form, timeframe: event.target.value })} placeholder="1h" /></label></div>
          <div className="form-row"><label className="form-label">SOURCE<input required maxLength={64} value={form.source} onChange={(event) => setForm({ ...form, source: event.target.value })} placeholder="csv" /></label>
            <label className="form-label">ROWS<input type="number" min="0" step="1" required value={form.rows} onChange={(event) => setForm({ ...form, rows: event.target.value })} /></label></div>
          {formError && <ErrorMessage>{formError}</ErrorMessage>}{message && <p className="success-message" role="status">{message}</p>}
          <button className="button button-primary" type="submit" disabled={saving}><Plus size={15} aria-hidden="true" />{saving ? "Registering…" : "Register dataset"}</button>
        </form>
      </section>
    </div>
  </>;
}
