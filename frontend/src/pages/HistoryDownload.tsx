import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { requestJson } from "../api";
import "./HistoryDownload.css";

type Preview = {
  ready: true;
  dataset_id: string;
  revision: string;
  rows: number;
  matched_minutes: number;
  median_spread: number;
  unmatched: number;
  crossed: number;
  partial: number;
  empty_weekdays: string[];
  validation: {
    status: string;
    missing_bars: number;
    first_ts: string;
    last_ts: string;
    warnings: unknown[];
    errors: unknown[];
  };
};
type Progress = {
  ready: false;
  completed: number;
  total: number;
  through: string;
  side: string;
};
type Audit = {
  flat: number;
  longest: number;
  saturday: number;
  empty_weekdays: string[];
};
const headers = { "X-AMIS-Research": "1", "Content-Type": "application/json" };
const utc = (ago: number) =>
  new Date(Date.now() - ago * 86400000).toISOString().slice(0, 10);

export function HistoryDownload({ refresh }: { refresh: () => void }) {
  const starter=new URLSearchParams(window.location.search).get("starter")==="gbp";
  const [instrument, setInstrument] = useState(starter?"GBPUSD":"XAUUSD");
  const [start, setStart] = useState(starter?"2025-01-06":utc(7));
  const [end, setEnd] = useState(starter?"2025-01-18":utc(0));
  const [busy, setBusy] = useState<"download" | "import" | null>(null);
  const [error, setError] = useState("");
  const [progress, setProgress] = useState<Progress | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [saved, setSaved] = useState("");
  const [paused, setPaused] = useState(false);
  const stop = useRef(false);
  useEffect(
    () => () => {
      stop.current = true;
    },
    [],
  );
  function reset() {
    setPreview(null);
    setProgress(null);
    setError("");
    setSaved("");
    setPaused(false);
  }
  const days = (Date.parse(end) - Date.parse(start)) / 86400000;
  async function download() {
    if (busy) return;
    reset();
    setBusy("download");
    stop.current = false;
    try {
      for (let i = 0; i < 55 && !stop.current; i++) {
        const p = await requestJson<Progress | Preview>("/history/step", {
          method: "POST",
          headers,
          body: JSON.stringify({ instrument, start, end }),
        });
        if (p.ready) {
          setPreview(p);
          return;
        }
        setProgress(p);
      }
      setPaused(true);
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(null);
    }
  }
  async function commit() {
    if (!preview || busy) return;
    setBusy("import");
    setError("");
    try {
      const result = await requestJson<{ dataset_id: string }>(
        "/history/import",
        {
          method: "POST",
          headers,
          body: JSON.stringify({
            instrument,
            start,
            end,
            revision: preview.revision,
          }),
        },
      );
      setSaved(result.dataset_id);
      refresh();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(null);
    }
  }
  return (
    <section className="panel feed-panel">
      <div className="eyebrow">HISTORICAL DATA / DUKASCOPY</div>
      <h2>Download market history</h2>
      <p>
        Complete UTC days · M1 bid and ask → estimated M5 midpoint · up to 366
        days
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void download();
        }}
      >
        <fieldset disabled={!!busy}>
          <label className="form-label">
            Market
            <select
              value={instrument}
              onChange={(e) => {
                reset();
                setInstrument(e.target.value);
              }}
            >
              {["XAUUSD", "US30", "US100", "GBPUSD", "EURUSD"].map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          </label>
          <label className="form-label">
            Start · inclusive
            <input
              required
              type="date"
              min="2014-01-01"
              max={utc(1)}
              value={start}
              onChange={(e) => {
                reset();
                setStart(e.target.value);
              }}
            />
          </label>
          <label className="form-label">
            End · exclusive
            <input
              required
              type="date"
              max={utc(0)}
              value={end}
              onChange={(e) => {
                reset();
                setEnd(e.target.value);
              }}
            />
          </label>
          <button
            className="button button-primary"
            disabled={!(days >= 1 && days <= 366)}
          >
            {busy === "download"
              ? "Downloading…"
              : paused || error
                ? "Resume download"
                : "Download and review"}
          </button>
        </fieldset>
      </form>
      {!(days >= 1 && days <= 366) && (
        <p role="alert">Select between 1 and 366 complete days.</p>
      )}
      <p>
        Each request sends the symbol and dates to Dukascopy. Completed parts
        are cached locally. Retry the same dates to resume.
      </p>
      {busy === "download" && (
        <button
          className="button"
          onClick={() => {
            stop.current = true;
            setPaused(true);
          }}
          disabled={paused}
        >
          {paused ? "Pausing…" : "Pause after part"}
        </button>
      )}
      {progress && !preview && (
        <p role="status">
          <progress value={progress.completed} max={progress.total} />{" "}
          {progress.completed} / {progress.total} parts · {progress.side} before{" "}
          {progress.through}{" "}
          {paused
            ? "· paused"
            : progress.completed === progress.total
              ? "· assembling candles"
              : ""}
        </p>
      )}
      {error && <p role="alert">{error}</p>}
      {preview && (
        <>
          <div className="metric-row">
            {[
              ["M5 bars", preview.rows],
              ["Median M1 closing spread", preview.median_spread],
              ["Dropped partial buckets", preview.partial],
            ].map(([k, v]) => (
              <div className="metric" key={k}>
                <span>{k}</span>
                <strong>{v}</strong>
              </div>
            ))}
          </div>
          <p>
            {preview.validation.status} · {preview.validation.first_ts} →{" "}
            {preview.validation.last_ts}
            <br />
            {preview.matched_minutes} paired minutes · {preview.unmatched}{" "}
            unmatched · {preview.crossed} crossed ·{" "}
            {preview.validation.missing_bars} missing session bars flagged
          </p>
          {preview.empty_weekdays.length > 0 && (
            <p role="alert">
              Weekdays without complete bars, including possible holidays:{" "}
              {preview.empty_weekdays.join(", ")}
            </p>
          )}
          {[...preview.validation.errors, ...preview.validation.warnings].map(
            (w, i) => (
              <p key={i}>{JSON.stringify(w)}</p>
            ),
          )}
          <p>
            Midpoint highs and lows are estimates. Studio pre-fills the median spread when positive. Imported data remains
            unverified. Check your broker’s spread before testing.
          </p>
          {saved ? (
            <div className="import-success">
              Saved {saved} ·{" "}
              <Link
                className="inline-link"
                to={"/studio?dataset=" + encodeURIComponent(saved)+"&observed_spread="+preview.median_spread}
              >
                Open in Strategy Studio
              </Link>
            </div>
          ) : (
            <button
              className="button button-primary"
              disabled={
                !!busy ||
                !["valid", "warning"].includes(preview.validation.status) ||
                preview.validation.errors.length > 0
              }
              onClick={commit}
            >
              {busy === "import" ? "Saving…" : "Save reviewed history"}
            </button>
          )}
        </>
      )}
    </section>
  );
}

export function AuditButton({ id }: { id: string }) {
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  async function check() {
    setBusy(true);
    try {
      const a = await requestJson<Audit>(
        "/history/audit?dataset_id=" + encodeURIComponent(id),
        { headers },
      );
      setMessage(
        a.flat +
          " flat bars · longest flat sequence " +
          a.longest +
          " · " +
          a.saturday +
          " Saturday bars (UTC) · " +
          a.empty_weekdays.length +
          " empty weekdays between first and last bar" +
          (a.empty_weekdays.length
            ? " (" + a.empty_weekdays.join(", ") + ")"
            : "") +
          ". These are checks, not proof of bad data.",
      );
    } catch (e) {
      setMessage(String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <button disabled={busy} className="button button-compact" onClick={check}>
        {busy ? "Checking…" : "Audit bars"}
      </button>
      {message && (
        <p className="feed-audit" role="status">
          {message}
        </p>
      )}
    </>
  );
}
