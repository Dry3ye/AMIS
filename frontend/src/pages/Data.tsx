import { Link } from "react-router-dom";
import { AuditButton, HistoryDownload } from "./HistoryDownload";
import { useEffect, useRef, useState } from "react";
import {
  ArrowUpRight, CheckCircle2, Database, FileUp, ShieldAlert, TriangleAlert, Upload,
} from "lucide-react";
import { importDataset, listResearchDatasets, previewDataset } from "../api";
import { dateTime, number } from "../format";
import type { DatasetSummary, ImportResult, ValidationReport } from "../types";
import { EmptyState, ErrorMessage, PageHeader, PanelHeader, StatusBadge } from "../components/UI";

const INSTRUMENTS = ["XAUUSD", "US30", "US100", "GBPUSD", "EURUSD"] as const;
const MAX_BYTES = 25 * 1024 * 1024;

type Preview = Awaited<ReturnType<typeof previewDataset>>;

interface Candidate {
  filename: string;
  content: string;
  size: number;
  checksum: string;
}

/** Cheap structural check before spending a request on the server's validator. */
function headerIssue(text: string): string {
  const header = text.slice(0, text.indexOf("\n")).toLowerCase().replace(/\s+/g, "");
  const required = ["timestamp", "open", "high", "low", "close"];
  const missing = required.filter((column) => !header.includes(column));
  return missing.length ? `CSV is missing column(s): ${missing.join(", ")}` : "";
}

/** SHA-256 for the file banner. WebCrypto needs a secure context, so a plain
 *  loopback HTTP page may not have it; the authoritative checksum always comes
 *  from the server, and the banner just shows a local preview of it. */
async function sha256(text: string): Promise<string> {
  if (typeof crypto !== "undefined" && crypto.subtle) {
    try {
      const buffer = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
      return Array.from(new Uint8Array(buffer))
        .map((byte) => byte.toString(16).padStart(2, "0")).join("");
    } catch {
      /* fall through */
    }
  }
  return "pending-server";
}

/** Blob.text() is not available in every browser/jsdom build; FileReader is. */
function readText(file: File): Promise<string | null> {
  return new Promise((resolve) => {
    const reader = new FileReader();
    reader.onload = () => resolve(typeof reader.result === "string" ? reader.result : null);
    reader.onerror = () => resolve(null);
    reader.readAsText(file);
  });
}

export function Data() {
  const [datasets, setDatasets] = useState<DatasetSummary[] | null>(null);
  const [listError, setListError] = useState("");
  const [candidate, setCandidate] = useState<Candidate | null>(null);
  const [datasetId, setDatasetId] = useState("");
  const [instrument, setInstrument] = useState<(typeof INSTRUMENTS)[number]>("XAUUSD");
  const [timeframe, setTimeframe] = useState("5m");
  const [acknowledgeNaive, setAcknowledgeNaive] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [previewError, setPreviewError] = useState("");
  const [previewing, setPreviewing] = useState(false);
  const [importResult, setImportResult] = useState<ImportResult | null>(null);
  const [importError, setImportError] = useState("");
  const [importing, setImporting] = useState(false);
  const fileInput = useRef<HTMLInputElement | null>(null);

  function refresh() {
    const controller = new AbortController();
    setListError("");
    listResearchDatasets(controller.signal)
      .then((rows) => { if (!controller.signal.aborted) setDatasets(rows); })
      .catch((error: Error) => { if (!controller.signal.aborted) setListError(error.message); });
    return () => controller.abort();
  }

  useEffect(() => refresh(), []);

  function resetPreview() {
    setPreview(null);
    setPreviewError("");
    setImportResult(null);
    setImportError("");
  }

  async function onFile(file: File | undefined) {
    resetPreview();
    if (!file) return;
    if (file.size > MAX_BYTES) {
      setPreviewError("File is larger than 25 MB. Split the export by month.");
      setCandidate(null);
      return;
    }
    const content = await readText(file);
    if (content === null) {
      setPreviewError("Could not read that file. Re-export it and try again.");
      setCandidate(null);
      return;
    }
    const issue = headerIssue(content);
    if (issue) {
      setPreviewError(issue);
      setCandidate(null);
      return;
    }
    const checksum = await sha256(content);
    setCandidate({ filename: file.name, content, size: file.size, checksum });
    if (!datasetId) {
      setDatasetId(file.name.replace(/\.[^.]+$/, "").replace(/[^a-zA-Z0-9._-]/g, "_").slice(0, 120));
    }
  }

  async function runPreview() {
    if (!candidate) return;
    const controller = new AbortController();
    setPreviewing(true);
    resetPreview();
    try {
      const result = await previewDataset(
        {
          filename: candidate.filename,
          instrument_id: instrument,
          timeframe,
          acknowledge_naive_utc: acknowledgeNaive,
          content: candidate.content,
        },
        controller.signal,
      );
      if (!controller.signal.aborted) setPreview(result);
    } catch (error) {
      if (!controller.signal.aborted) setPreviewError((error as Error).message);
    } finally {
      if (!controller.signal.aborted) setPreviewing(false);
    }
    return () => controller.abort();
  }

  async function commit() {
    if (!candidate || !datasetId || importing) return;
    const controller = new AbortController();
    setImporting(true);
    setImportError("");
    try {
      const result = await importDataset(
        {
          dataset_id: datasetId,
          filename: candidate.filename,
          instrument_id: instrument,
          timeframe,
          acknowledge_naive_utc: acknowledgeNaive,
          content: candidate.content,
        },
        controller.signal,
      );
      if (controller.signal.aborted) return;
      setImportResult(result);
      setPreview(null);
      refresh();
    } catch (error) {
      if (!controller.signal.aborted) setImportError((error as Error).message);
    } finally {
      if (!controller.signal.aborted) setImporting(false);
    }
  }

  const validation: ValidationReport | null = preview?.validation ?? null;
  const canImport = Boolean(candidate && datasetId.trim() && (validation?.status === "valid" || validation?.status === "warning") && validation.errors.length === 0);

  return (
    <>
      <PageHeader
        eyebrow="RESEARCH WORKSPACE / DATA"
        title="Market data"
        description="Download market history or validate a broker export for session experiments."
        actions={
          <a className="button" href="/api/v1/research/datasets" target="_blank" rel="noreferrer">
            <Database size={15} aria-hidden="true" /> API index
          </a>
        }
      />

      <HistoryDownload refresh={refresh} />
      <div className="section-line">
        <span><i /> IMPORT PIPELINE <b>/ 01</b></span>
        <span>VALIDATION RUNS BEFORE ANY WRITE</span>
      </div>

      <div className="content-grid data-layout">
        <section className="panel">
          <PanelHeader eyebrow="DATA / 01" title="Import a CSV" action={<FileUp size={18} className="subtle-icon" aria-hidden="true" />} />
          <div className="form">
            <label className="file-drop">
              <input
                ref={fileInput}
                type="file"
                accept=".csv,text/csv"
                onChange={(event) => onFile(event.target.files?.[0])}
              />
              <Upload size={20} aria-hidden="true" />
              <strong>{candidate ? candidate.filename : "Choose a 5-minute CSV"}</strong>
              <small>
                {candidate
                  ? `${number(candidate.size / 1024, 1)} KB · ${
                      candidate.checksum === "pending-server"
                        ? "checksum verified on import"
                        : `sha256 ${candidate.checksum.slice(0, 16)}…`
                    }`
                  : "timestamp,open,high,low,close — one row per five minutes, one instrument"}
              </small>
            </label>

            <div className="field-row">
              <label className="field">
                <span>Instrument</span>
                <select value={instrument} onChange={(event) => setInstrument(event.target.value as typeof instrument)}>
                  {INSTRUMENTS.map((item) => <option key={item} value={item}>{item}</option>)}
                </select>
              </label>
              <label className="field">
                <span>Timeframe</span>
                <select value={timeframe} onChange={(event) => setTimeframe(event.target.value)}>
                  <option value="5m">5m</option>
                  <option value="1m">1m</option>
                  <option value="15m">15m</option>
                </select>
              </label>
              <label className="field">
                <span>Dataset id</span>
                <input value={datasetId} onChange={(event) => setDatasetId(event.target.value)} placeholder="ds.xauusd.jan" />
              </label>
            </div>
            <p className="form-note">
              Only 5m datasets can feed the session lab. Other timeframes import and validate,
              but the run form rejects them rather than silently resampling.
            </p>

            <label className="field checkbox-field">
              <input type="checkbox" checked={acknowledgeNaive} onChange={(event) => setAcknowledgeNaive(event.target.checked)} />
              <span>Timestamps have no offset — read them as UTC</span>
            </label>

            <div className="button-row">
              <button className="button" type="button" onClick={runPreview} disabled={!candidate || previewing}>
                <CheckCircle2 size={15} aria-hidden="true" /> {previewing ? "Validating…" : "Validate"}
              </button>
              <button className="button button-primary" type="button" onClick={commit} disabled={!canImport || importing}>
                <Upload size={15} aria-hidden="true" /> {importing ? "Importing…" : "Import dataset"}
              </button>
            </div>

            {previewError && <ErrorMessage>{previewError}</ErrorMessage>}
            {importError && <ErrorMessage>{importError}</ErrorMessage>}
          </div>
        </section>

        <section className="panel">
          <PanelHeader eyebrow="DATA / 02" title="Validation" action={validation ? <StatusBadge status={validation.status} /> : undefined} />
          {!validation ? (
            <EmptyState title="Nothing validated yet" description="Choose a CSV and validate it. Nothing is written until the file passes." />
          ) : (
            <div className="validation-panel">
              <div className="metric-row">
                <div className="metric"><span>Rows</span><strong>{validation.rows}</strong></div>
                <div className="metric"><span>Missing bars</span><strong className={validation.missing_bars ? "negative" : ""}>{validation.missing_bars}</strong></div>
                <div className="metric"><span>Scheduled closures</span><strong>{validation.scheduled_closures}</strong></div>
              </div>
              {preview && (
                <dl className="kv">
                  <div><dt>Instrument</dt><dd>{preview.instrument_id}</dd></div>
                  <div><dt>Timeframe</dt><dd>{preview.timeframe}</dd></div>
                  <div><dt>First bar</dt><dd>{dateTime(preview.first_ts)}</dd></div>
                  <div><dt>Last bar</dt><dd>{dateTime(preview.last_ts)}</dd></div>
                  <div><dt>Checksum</dt><dd className="mono">{preview.checksum.slice(0, 24)}…</dd></div>
                </dl>
              )}
              {validation.warnings.length > 0 && (
                <ul className="issue-list warn">
                  {validation.warnings.map((warning, index) => (
                    <li key={index}><TriangleAlert size={14} aria-hidden="true" />{typeof warning === "string" ? warning : JSON.stringify(warning)}</li>
                  ))}
                </ul>
              )}
            </div>
          )}
          {importResult && (
            <div className="import-success" role="status">
              <CheckCircle2 size={18} aria-hidden="true" />
              <div>
                <strong>Imported {importResult.dataset_id}</strong>
                <p>{importResult.rows} bars · {dateTime(importResult.first_ts)} → {dateTime(importResult.last_ts)}</p>
                <a className="inline-link" href="/session-lab">
                  Run an experiment <ArrowUpRight size={14} aria-hidden="true" />
                </a>
              </div>
            </div>
          )}
        </section>
      </div>

      <div className="section-line">
        <span><i /> TRUSTED DATASETS <b>/ 02</b></span>
        <span>{datasets ? `${datasets.length} IMPORTED` : "LOADING"}</span>
      </div>

      <section className="panel">
        <PanelHeader eyebrow="DATA / 03" title="Imported datasets" action={<ShieldAlert size={16} className="subtle-icon" aria-hidden="true" />} />
        {listError ? (
          <ErrorMessage>{listError}</ErrorMessage>
        ) : !datasets ? (
          <div className="table-message">Loading datasets…</div>
        ) : !datasets.length ? (
          <EmptyState title="No datasets imported" description="Import a broker export above to start researching." />
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>DATASET</th><th>INSTRUMENT</th><th>TIMEFRAME</th>
                  <th className="num">ROWS</th><th>FIRST BAR</th><th>LAST BAR</th><th>CHECKSUM</th><th>QUALITY</th>
                </tr>
              </thead>
              <tbody>
                {datasets.map((row) => (
                  <tr key={row.dataset_id}>
                    <td className="table-id">{row.dataset_id}</td>
                    <td>{row.symbol}</td>
                    <td>{row.timeframe}</td>
                    <td className="num">{row.rows}</td>
                    <td>{dateTime(row.first_ts)}</td>
                    <td>{dateTime(row.last_ts)}</td>
                    <td className="mono">{row.checksum ? `${row.checksum.slice(0, 12)}…` : "—"}</td>
                    <td>{["5m","m5"].includes(row.timeframe.toLowerCase()) && <><Link className="inline-link" to={"/studio?dataset="+encodeURIComponent(row.dataset_id)}>Build strategy</Link> · <AuditButton id={row.dataset_id} /></>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
