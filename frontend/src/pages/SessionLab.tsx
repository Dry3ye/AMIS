import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowDownToLine, CirclePlay, Database, FlaskConical, ShieldAlert,
} from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import {
  createRun, getSessionRun, listResearchDatasets, listSessionWindows, researchExportUrl,
  selectTargets,
} from "../api";
import type { SessionWindowInfo, TargetSelectionRow } from "../api";
import { humanize, number, percent, signed } from "../format";
import type {
  DatasetSummary, SessionModel, SessionReport, SessionRunDetail, TradeRow,
} from "../types";
import { EmptyState, ErrorMessage, PageHeader, PanelHeader, StatusBadge } from "../components/UI";

const MODELS: { id: SessionModel; label: string; blurb: string }[] = [
  { id: "opening_break", label: "Opening break", blurb: "Range expansion out of the first hour" },
  { id: "trend_pullback", label: "Trend pullback", blurb: "Continuation after an efficient leg" },
  { id: "sweep_reclaim", label: "Sweep reclaim", blurb: "Failed extension back into the range" },
];

const INSTRUMENTS = [
  { id: "XAUUSD", label: "Gold" },
  { id: "US30", label: "Dow 30" },
  { id: "US100", label: "Nasdaq 100" },
] as const;

type InstrumentId = (typeof INSTRUMENTS)[number]["id"];

interface FormState {
  instrument: InstrumentId;
  datasetId: string;
  useFixture: boolean;
  models: SessionModel[];
  auto: boolean;
  spread: string;
  slippage: string;
  fee: string;
  targetR: string;
}

const DEFAULT_FORM: FormState = {
  instrument: "XAUUSD",
  datasetId: "",
  useFixture: false,
  models: ["opening_break", "trend_pullback", "sweep_reclaim"],
  auto: true,
  spread: "0.30",
  slippage: "0.05",
  fee: "0.05",
  targetR: "1.5",
};

export function SessionLab() {
  const [params, setParams] = useSearchParams();
  const selectedId = params.get("run");
  const [form, setForm] = useState<FormState>(DEFAULT_FORM);
  const [datasets, setDatasets] = useState<DatasetSummary[] | null>(null);
  const [datasetError, setDatasetError] = useState("");
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState("");
  const [newRunId, setNewRunId] = useState("");
  const [detail, setDetail] = useState<SessionRunDetail | null>(null);
  const [detailError, setDetailError] = useState("");
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [targets, setTargets] = useState<TargetSelectionRow[] | null>(null);
  const [targetsError, setTargetsError] = useState("");
  const [targetsBusy, setTargetsBusy] = useState(false);
  const [trainingEnd, setTrainingEnd] = useState("2026-01-20T00:00");
  const [windows, setWindows] = useState<SessionWindowInfo[] | null>(null);
  const runController = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    listResearchDatasets(controller.signal)
      .then((rows) => {
        if (controller.signal.aborted) return;
        setDatasets(rows);
        const first = rows[0]?.dataset_id ?? "";
        setForm((current) => (current.datasetId || !first ? current : { ...current, datasetId: first }));
      })
      .catch((error: Error) => {
        if (!controller.signal.aborted) setDatasetError(error.message);
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    listSessionWindows("2026-01-05", controller.signal)
      .then((rows) => { if (!controller.signal.aborted) setWindows(rows); })
      .catch(() => { /* the calendar is informational; a failure must not block runs */ });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    setDetail(null);
    setDetailError("");
    if (!selectedId) {
      setLoadingDetail(false);
      return;
    }
    const controller = new AbortController();
    setLoadingDetail(true);
    getSessionRun(selectedId, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setDetail(data);
      })
      .catch((error: Error) => {
        if (!controller.signal.aborted) setDetailError(error.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingDetail(false);
      });
    return () => controller.abort();
  }, [selectedId]);

  useEffect(() => () => runController.current?.abort(), []);

  const report: SessionReport | null = detail?.report?.report ?? null;

  const canRun = useMemo(() => {
    if (form.useFixture) return true;
    return form.datasetId !== "" && form.models.length > 0;
  }, [form]);

  function update<K extends keyof FormState>(key: K, value: FormState[K]) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function runTargetStudy() {
    if (!canRun || targetsBusy) return;
    setTargetsBusy(true);
    setTargetsError("");
    setTargets(null);
    try {
      const result = await selectTargets({
        instrument_id: form.instrument,
        dataset_id: form.useFixture ? null : form.datasetId,
        use_fixture: form.useFixture,
        costs: {
          spread_price: Number(form.spread) || 0,
          slippage_price: Number(form.slippage) || 0,
          fee_per_fill_usd: Number(form.fee) || 0,
        },
        // datetime-local has no offset; the API requires an instant, and every
        // research bound is UTC, so say so rather than letting the browser guess.
        training_end: trainingEnd ? `${trainingEnd}:00+00:00` : null,
      });
      setTargets(result.models);
    } catch (error) {
      setTargetsError((error as Error).message);
    } finally {
      setTargetsBusy(false);
    }
  }

  function toggleModel(model: SessionModel) {
    setForm((current) => {
      const active = current.models.includes(model);
      const next = active ? current.models.filter((item) => item !== model) : [...current.models, model];
      return { ...current, models: next.length ? next : current.models };
    });
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!canRun || running) return;
    runController.current?.abort();
    const controller = new AbortController();
    runController.current = controller;
    setRunning(true);
    setRunError("");
    setNewRunId("");
    try {
      const response = await createRun(
        {
          instrument_id: form.instrument,
          dataset_id: form.useFixture ? null : form.datasetId,
          use_fixture: form.useFixture,
          model: form.auto ? "auto" : form.models[0],
          models: form.models,
          auto: form.auto,
          costs: {
            spread_price: Number(form.spread) || 0,
            slippage_price: Number(form.slippage) || 0,
            fee_per_fill_usd: Number(form.fee) || 0,
          },
          sizing: { mode: "fixed_units", units: 1, risk_usd: 100 },
          execution: { mode: "next_open", target_anchor: "entry" },
          target_r: Number(form.targetR) || 1.5,
        },
        controller.signal,
      );
      if (controller.signal.aborted) return;
      setNewRunId(response.run_id);
      setParams({ run: response.run_id });
    } catch (error) {
      if (!controller.signal.aborted) setRunError((error as Error).message);
    } finally {
      if (!controller.signal.aborted) setRunning(false);
    }
  }

  return (
    <>
      <PageHeader
        eyebrow="RESEARCH WORKSPACE / SESSION LAB"
        title="Session lab"
        description="Five-minute London and New York experiments on one instrument at a time. One opportunity per session, execution costs included."
        actions={
          <Link className="button" to="/data">
            <Database size={15} aria-hidden="true" /> Manage data
          </Link>
        }
      />

      <div className="section-line">
        <span><i /> EXPERIMENT SETUP <b>/ 01</b></span>
        <span>LOOPBACK ONLY · LIVE EXECUTION DISABLED</span>
      </div>

      <div className="content-grid session-layout">
        <section className="panel">
          <PanelHeader eyebrow="SESSION LAB / 01" title="Run parameters" action={<FlaskConical size={18} className="subtle-icon" aria-hidden="true" />} />
          <form className="form session-form" onSubmit={submit}>
            <fieldset disabled={running}>
              <label className="field">
                <span>Instrument</span>
                <select value={form.instrument} onChange={(event) => update("instrument", event.target.value as InstrumentId)}>
                  {INSTRUMENTS.map((item) => (
                    <option key={item.id} value={item.id}>{item.label} · {item.id}</option>
                  ))}
                </select>
                <small>Each instrument is a separate market. One instrument per run.</small>
                {windows && (
                  <span className="session-calendar">
                    {windows.map((window) => (
                      <span key={window.name} className="calendar-chip">
                        <strong>{humanize(window.name)}</strong>
                        <span>
                          {window.start_local}–{window.end_local} local ·{" "}
                          {window.display_example} {window.display_timezone.split("/")[1]}
                        </span>
                      </span>
                    ))}
                    <span className="calendar-note">
                      Johannesburg time for 5 Jan 2026; moves with DST.
                    </span>
                  </span>
                )}
              </label>

              <label className="field checkbox-field">
                <input
                  type="checkbox"
                  checked={form.useFixture}
                  onChange={(event) => update("useFixture", event.target.checked)}
                />
                <span>Use the labelled offline fixture</span>
              </label>
              {form.useFixture && (
                <p className="form-note">
                  <ShieldAlert size={14} aria-hidden="true" />
                  Deterministic test data. It proves the pipeline is reproducible; it is not a
                  performance result.
                </p>
              )}

              {!form.useFixture && (
                <label className="field">
                  <span>Dataset</span>
                  <select
                    value={form.datasetId}
                    onChange={(event) => update("datasetId", event.target.value)}
                  >
                    {!datasets?.length && <option value="">No datasets imported yet</option>}
                    {datasets?.map((item) => (
                      <option key={item.dataset_id} value={item.dataset_id}>
                        {item.dataset_id} · {item.symbol} · {item.rows} rows
                      </option>
                    ))}
                  </select>
                  {datasetError ? (
                    <small className="field-error">{datasetError}</small>
                  ) : (
                    <small>Import a broker export on the Data page first.</small>
                  )}
                </label>
              )}

              <div className="field">
                <span>Models</span>
                <div className="model-grid">
                  {MODELS.map((model) => {
                    const active = form.models.includes(model.id);
                    return (
                      <button
                        key={model.id}
                        type="button"
                        className={`model-chip${active ? " active" : ""}`}
                        aria-pressed={active}
                        onClick={() => toggleModel(model.id)}
                      >
                        <strong>{model.label}</strong>
                        <small>{model.blurb}</small>
                      </button>
                    );
                  })}
                </div>
              </div>

              <label className="field checkbox-field">
                <input
                  type="checkbox"
                  checked={form.auto}
                  onChange={(event) => update("auto", event.target.checked)}
                />
                <span>Auto priority (opening break → trend pullback → sweep reclaim)</span>
              </label>
              {!form.auto && (
                <p className="form-note">
                  <ShieldAlert size={14} aria-hidden="true" />
                  With auto priority off, only {MODELS.find((m) => m.id === form.models[0])?.label} runs.
                  Compare models with separate runs.
                </p>
              )}

              <div className="field-row">
                <label className="field">
                  <span>Spread (price)</span>
                  <input inputMode="decimal" value={form.spread} onChange={(event) => update("spread", event.target.value)} />
                </label>
                <label className="field">
                  <span>Slippage / side</span>
                  <input inputMode="decimal" value={form.slippage} onChange={(event) => update("slippage", event.target.value)} />
                </label>
                <label className="field">
                  <span>Fee / fill (USD)</span>
                  <input inputMode="decimal" value={form.fee} onChange={(event) => update("fee", event.target.value)} />
                </label>
                <label className="field">
                  <span>Target (R)</span>
                  <input inputMode="decimal" value={form.targetR} onChange={(event) => update("targetR", event.target.value)} />
                </label>
              </div>

              <p className="form-note">
                Targets are measured from the executed entry, not the signal close, so a 1.5R
                trade is 1.5R after the fill.
              </p>

              <button className="button button-primary" type="submit" disabled={!canRun || running}>
                <CirclePlay size={16} aria-hidden="true" /> {running ? "Running…" : "Run experiment"}
              </button>
              {runError && <ErrorMessage>{runError}</ErrorMessage>}
              {newRunId && !runError && (
                <p className="form-note success-note">
                  Run <code>{newRunId}</code> persisted. Results below.
                </p>
              )}
            </fieldset>
          </form>
        </section>

        <section className="panel">
          <PanelHeader
            eyebrow="SESSION LAB / 03"
            title="Result"
            action={
              selectedId ? (
                <span className="panel-actions">
                  <a className="button button-compact" href={researchExportUrl(selectedId, "csv")}>
                    <ArrowDownToLine size={14} aria-hidden="true" /> Trades CSV
                  </a>
                  <a className="button button-compact" href={researchExportUrl(selectedId, "export")}>
                    <ArrowDownToLine size={14} aria-hidden="true" /> Full export
                  </a>
                </span>
              ) : undefined
            }
          />
          {!selectedId ? (
            <EmptyState
              title="No run selected"
              description="Configure an experiment and run it, or open a run from the history."
              action={{ label: "View all runs", to: "/runs" }}
            />
          ) : detailError ? (
            <ErrorMessage>{detailError}</ErrorMessage>
          ) : loadingDetail ? (
            <div className="table-message">Loading run…</div>
          ) : report ? (
            <RunResult report={report} detail={detail} />
          ) : null}
        </section>
      </div>

      <div className="section-line">
        <span><i /> TARGET STUDY <b>/ 04</b></span>
        <span>IN-SAMPLE · HOLDOUT NEVER SIMULATED</span>
      </div>
        <section className="panel">
          <PanelHeader
            eyebrow="SESSION LAB / 04"
            title="Target study"
            action={<span className="panel-eyebrow">1R · 1.5R · 2R · 2.5R</span>}
          />
          <div className="target-study">
            <p className="form-note">
              Compares each target multiple by re-simulating the training bars. The holdout
              is never simulated here. Below {targets?.[0]?.min_training_trades ?? 30} training
              trades the 1.5R fallback is kept and flagged rather than guessed.
            </p>
            <div className="field-row">
              <label className="field">
                <span>Training ends (UTC)</span>
                <input
                  type="datetime-local"
                  value={trainingEnd}
                  onChange={(event) => setTrainingEnd(event.target.value)}
                />
              </label>
              <button
                className="button"
                type="button"
                onClick={runTargetStudy}
                disabled={!canRun || targetsBusy}
              >
                {targetsBusy ? "Comparing…" : "Compare targets"}
              </button>
            </div>
            {targetsError && <ErrorMessage>{targetsError}</ErrorMessage>}
            <div className="target-study-grid">
            {targets?.map((row) => (
              <div key={row.model} className="target-row">
                <div className="target-row-head">
                  <strong>{humanize(row.model)}</strong>
                  <span className={row.selected ? "positive" : ""}>
                    {row.target_r}R ·{" "}
                    {row.selected ? "selected" : `fallback (${humanize(row.reason)})`}
                  </span>
                </div>
                <table className="compact-table">
                  <thead>
                    <tr>
                      <th>Target</th><th className="num">Trades</th>
                      <th className="num">Win rate</th><th className="num">Net</th>
                    </tr>
                  </thead>
                  <tbody>
                    {row.candidates.map((candidate) => (
                      <tr
                        key={candidate.target_r}
                        className={
                          row.selected && candidate.target_r === row.target_r ? "selected-row" : ""
                        }
                      >
                        <td>{candidate.target_r}R</td>
                        <td className="num">{candidate.trades}</td>
                        <td className="num">{percent(candidate.win_rate)}</td>
                        <td className={`num ${candidate.net_pnl >= 0 ? "positive" : "negative"}`}>
                          {signed(candidate.net_pnl)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <small className="target-foot">
                  {row.training_trades} training trades · {row.discarded_boundary} discarded at the cut
                </small>
              </div>
            ))}
            </div>
          </div>
        </section>
    </>
  );
}

function RunResult({ report, detail }: { report: SessionReport; detail: SessionRunDetail | null }) {
  const manifest = detail?.manifest?.manifest;
  const fixture = manifest?.dataset?.is_fixture ?? false;
  const byModel = Object.entries(report.by_model ?? {});
  const bySession = Object.entries(report.sessions?.by_name ?? {});

  return (
    <div className="run-result">
      {fixture && (
        <div className="fixture-banner" role="note">
          <ShieldAlert size={15} aria-hidden="true" />
          <span>
            <strong>Fixture data.</strong> These numbers validate the accounting and reporting
            pipeline. They are not evidence of profitability on a real feed.
          </span>
        </div>
      )}

      <div className="metric-row">
        <Metric label="Net P&L" value={signed(report.net_pnl)} tone={report.net_pnl >= 0 ? "positive" : "negative"} />
        <Metric label="Gross" value={signed(report.gross_pnl)} />
        <Metric label="Costs" value={number(report.total_costs, 2)} />
        <Metric label="Trades" value={String(report.trade_count)} />
        <Metric label="Win rate" value={percent(report.win_rate)} />
        <Metric label="Expectancy" value={report.expectancy_r === null ? "—" : `${number(report.expectancy_r, 3)}R`} />
        <Metric label="Coverage" value={percent(report.coverage)} hint="traded / eligible sessions" />
        <Metric
          label="Max DD"
          value={number(report.max_closed_drawdown, 2)}
          hint="closed-trade drawdown"
        />
      </div>

      <div className="result-grid">
        <div className="mini-panel">
          <div className="panel-eyebrow">COST DECOMPOSITION</div>
          <dl className="kv">
            <div><dt>Spread</dt><dd>{number(report.cost_breakdown.spread, 2)}</dd></div>
            <div><dt>Slippage</dt><dd>{number(report.cost_breakdown.slippage, 2)}</dd></div>
            <div><dt>Fees</dt><dd>{number(report.cost_breakdown.fees, 2)}</dd></div>
            <div><dt>Net ÷ gross</dt><dd>{report.gross_pnl ? percent(report.net_pnl / report.gross_pnl) : "—"}</dd></div>
          </dl>
        </div>

        <div className="mini-panel">
          <div className="panel-eyebrow">BY MODEL</div>
          {byModel.length ? (
            <table className="compact-table">
              <thead><tr><th>Model</th><th className="num">Trades</th><th className="num">Net</th></tr></thead>
              <tbody>
                {byModel.map(([name, stats]) => (
                  <tr key={name}>
                    <td>{humanize(name)}</td>
                    <td className="num">{stats.trades}</td>
                    <td className={`num ${stats.net_pnl >= 0 ? "positive" : "negative"}`}>{signed(stats.net_pnl)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <p className="table-message">No trades were produced.</p>}
        </div>

        <div className="mini-panel">
          <div className="panel-eyebrow">BY SESSION</div>
          <table className="compact-table">
            <thead><tr><th>Session</th><th className="num">Eligible</th><th className="num">Traded</th><th className="num">Coverage</th></tr></thead>
            <tbody>
              {bySession.map(([name, stats]) => (
                <tr key={name}>
                  <td>{humanize(name)}</td>
                  <td className="num">{stats.eligible}</td>
                  <td className="num">{stats.traded}</td>
                  <td className="num">{percent(stats.coverage)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <dl className="kv">
            <div><dt>Skipped</dt><dd>{report.sessions.skipped}</dd></div>
            <div><dt>Invalid windows</dt><dd>{report.sessions.invalid}</dd></div>
          </dl>
        </div>
      </div>

      {manifest && (
        <div className="mini-panel provenance">
          <div className="panel-eyebrow">PROVENANCE · {detail?.run_id}</div>
          <dl className="kv">
            <div><dt>Dataset</dt><dd>{manifest.dataset.dataset_id ?? "fixture"}</dd></div>
            <div><dt>Checksum</dt><dd className="mono">{manifest.dataset.source_checksum.slice(0, 16)}…</dd></div>
            <div><dt>Bars</dt><dd>{manifest.dataset.rows}</dd></div>
            <div><dt>Window</dt><dd>{String(manifest.evaluation.start)} → {String(manifest.evaluation.end)}</dd></div>
            <div><dt>Strategy</dt><dd>{manifest.strategy} v{manifest.strategy_version}</dd></div>
            <div><dt>Timeframe</dt><dd>{manifest.timeframe} · {manifest.model}</dd></div>
            <div><dt>Status</dt><dd><StatusBadge status={report.status} /></dd></div>
          </dl>
        </div>
      )}

      <TradeTable trades={detail?.trades ?? []} />
    </div>
  );
}

function Metric({ label, value, tone, hint }: { label: string; value: string; tone?: "positive" | "negative"; hint?: string }) {
  return (
    <div className="metric">
      <span>{label}</span>
      <strong className={tone ?? ""}>{value}</strong>
      {hint && <small>{hint}</small>}
    </div>
  );
}

function TradeTable({ trades }: { trades: TradeRow[] }) {
  if (!trades.length) {
    return <div className="mini-panel"><div className="panel-eyebrow">TRADE LEDGER</div><p className="table-message">This run produced no trades.</p></div>;
  }
  return (
    <div className="mini-panel">
      <div className="panel-eyebrow">TRADE LEDGER · {trades.length} TRADES</div>
      <div className="table-scroll">
        <table className="data-table compact">
          <thead>
            <tr>
              <th>#</th><th>Session</th><th>Model</th><th>Side</th>
              <th className="num">Entry</th><th className="num">Exit</th>
              <th className="num">Net</th><th className="num">R</th><th>Exit reason</th>
            </tr>
          </thead>
          <tbody>
            {trades.map((trade) => (
              <tr key={trade.trade_index}>
                <td>{trade.trade_index}</td>
                <td>{humanize(trade.session_name)} · {trade.session_date}</td>
                <td>{humanize(trade.model)}</td>
                <td className={trade.side === "long" ? "positive" : "negative"}>{trade.side.toUpperCase()}</td>
                <td className="num mono">{number(trade.entry_price, 2)}</td>
                <td className="num mono">{number(trade.exit_price, 2)}
                  {trade.flags?.includes("half_exit") && (
                    <details>
                      <summary>50/50 average</summary>
                      {trade.flags.filter(f => /^(half_at|half_price|final_price)=/.test(f)).map(f =>
                        <div key={f}>{humanize(f.split("=")[0])} {f.split("=")[1]}</div>
                      )}
                    </details>
                  )}
                </td>
                <td className={`num ${trade.net_pnl >= 0 ? "positive" : "negative"}`}>{signed(trade.net_pnl)}</td>
                <td className="num">{trade.net_r === null ? "—" : `${number(trade.net_r, 2)}R`}</td>
                <td>{humanize(trade.exit_reason)}{trade.flags?.includes("breakeven_armed") && " · BE armed"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
