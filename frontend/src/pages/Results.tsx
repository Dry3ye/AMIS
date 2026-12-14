import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getSessionRun, requestJson, researchExportUrl } from "../api";
import { PageHeader } from "../components/UI";
import type { TradeRow, SessionRunDetail } from "../types";
import "./Results.css";

type Bar = [number, number, number, number, number];
const usd = (n: number | null) => (n == null ? "—" : n.toFixed(2));
const clock = (n: number) =>
  new Date(n * 1000).toISOString().slice(0, 16).replace("T", " ");
const scale = (low: number, high: number, height: number) => (v: number) =>
  height - 16 - ((v - low) / (high - low || 1)) * (height - 32);

function Equity({ trades }: { trades: TradeRow[] }) {
  const values = [0];
  for (const t of trades) values.push(values[values.length - 1] + t.net_pnl);
  const y = scale(Math.min(...values), Math.max(...values), 124);
  const [point, focus] = useState<number | null>(null);
  const i = point ?? trades.length;
  return (
    <div className="result-card">
      <div className="eyebrow">
        Cumulative net USD · {i ? "After trade " + i : "Start"} ·{" "}
        {usd(values[i])}
      </div>
      <svg
        role="img"
        aria-label="Cumulative closed profit by trade"
        viewBox="0 0 900 124"
        preserveAspectRatio="none"
        style={{ width: "100%", height: 124 }}
        onMouseLeave={() => focus(null)}
        onMouseMove={(e) => {
          const rect = e.currentTarget.getBoundingClientRect();
          focus(
            Math.round(((e.clientX - rect.left) / rect.width) * trades.length),
          );
        }}
      >
        <path
          d={"M0 " + y(0) + " H900"}
          stroke="#54786a"
          strokeDasharray="4 5"
        />
        <polyline
          fill="none"
          stroke={values[trades.length] >= 0 ? "#69e3bb" : "#ff9884"}
          strokeWidth="2"
          points={values
            .map((v, k) => [(k * 900) / trades.length, y(v)].join(","))
            .join(" ")}
        />
        <circle
          cx={(i * 900) / trades.length}
          cy={y(values[i])}
          r="4"
          fill="white"
        />
      </svg>
    </div>
  );
}

function Price({ bars, trade }: { bars: Bar[]; trade: TradeRow }) {
  const start = Date.parse(trade.entry_time) / 1000,
    end = Date.parse(trade.exit_time) / 1000;
  const first = bars.findIndex((b) => b[0] >= start);
  const after = bars.findIndex((b) => b[0] >= end);
  const window = bars.slice(
    Math.max(0, first - 32),
    (after < 0 ? bars.length : after) + 12,
  );
  const levels: [string, number, string][] = [
    ["Entry", trade.entry_price, "#b6d7ff"],
    ["Stop", trade.stop_price, "#ff998a"],
    ["Target", trade.target_price, "#66e4b7"],
    ["Exit", trade.exit_price, "#ffce88"],
  ];
  const prices = levels
    .map((l) => l[1])
    .concat(window.flatMap((b) => [b[2], b[3]]));
  const y = scale(Math.min(...prices), Math.max(...prices), 260);
  const w = 900 / window.length;
  const [index, hover] = useState<number | null>(
    window.findIndex((b) => b[0] === start),
  );
  const bar = window[index ?? 0] ?? window[0];
  return (
    <div className="result-card">
      <div className="eyebrow">
        {trade.side} · {trade.session_name} · {trade.exit_reason} · USD{" "}
        {usd(trade.net_pnl)}
      </div>
      <p>
        {clock(bar[0])} UTC · O {bar[1]}　H {bar[2]}　L {bar[3]}　C {bar[4]}
      </p>
      <svg
        role="img"
        aria-label="Five minute candles with trade levels"
        viewBox="0 0 900 260"
        preserveAspectRatio="none"
        style={{ width: "100%", height: 260, cursor: "crosshair" }}
        onMouseMove={(e) => {
          const rect = e.currentTarget.getBoundingClientRect();
          hover(
            Math.floor(((e.clientX - rect.left) / rect.width) * window.length),
          );
        }}
      >
        {window.map(([t, o, h, l, c], i) => {
          const x = w * (i + 0.5),
            color = c >= o ? "#6ce5bf" : "#f48878";
          return (
            <g key={t}>
              {((t >= start && t <= end) || index === i) && (
                <rect
                  x={w * i}
                  width={w}
                  height={260}
                  fill={i === index ? "#315549" : "#17352c"}
                />
              )}
              <line x1={x} x2={x} y1={y(h)} y2={y(l)} stroke={color} />
              <rect
                x={x - w * 0.32}
                width={w * 0.64}
                y={y(Math.max(o, c))}
                height={Math.max(1, Math.abs(y(o) - y(c)))}
                fill={color}
              />
            </g>
          );
        })}
        {levels.map(([name, v, col]) => (
          <line
            key={name}
            x1="0"
            x2="900"
            y1={y(v)}
            y2={y(v)}
            stroke={col}
            strokeDasharray="6 5"
          />
        ))}
        {[
          [start, trade.entry_price],
          [end, trade.exit_price],
        ].map(([ts, v], i) => (
          <circle
            key={i}
            cx={(window.findIndex((b) => b[0] >= ts) + 0.5) * w}
            cy={y(v)}
            r="5"
            fill={i ? "#ffce88" : "#b6d7ff"}
            stroke="#091615"
          />
        ))}
      </svg>
      <div className="level-key">
        {levels.map(([name, v, col]) => (
          <span key={name} style={{ color: col }}>
            {name} {v}
          </span>
        ))}
      </div>
      <p>
        Shaded holding period · {trade.entry_time} → {trade.exit_time} ·
        Quantity {trade.quantity}
      </p>
    </div>
  );
}

export function Results() {
  const { id = "" } = useParams();
  return <Report key={id} id={id} />;
}
function Report({ id }: { id: string }) {
  const [data, setData] = useState<SessionRunDetail>();
  const [bars, setBars] = useState<Bar[]>([]);
  const [error, setError] = useState("");
  const [warning, setWarning] = useState("");
  const [idx, select] = useState(0);
  useEffect(() => {
    const ctrl = new AbortController();
    getSessionRun(id, ctrl.signal)
      .then(setData)
      .catch((e) => {
        if (!ctrl.signal.aborted) setError(String(e));
      });
    requestJson<Bar[]>("/studio/candles/" + encodeURIComponent(id), {
      signal: ctrl.signal,
      headers: { "X-AMIS-Research": "1" },
    })
      .then(setBars)
      .catch((e) => {
        if (!ctrl.signal.aborted) setWarning(String(e));
      });
    return () => ctrl.abort();
  }, [id]);
  if (error) return <p role="alert">{error}</p>;
  const m = data?.manifest?.manifest,
    r = data?.report?.report;
  if (!data || !m || !r)
    return (
      <p>
        {data
          ? "No report available for this run."
          : "Loading recorded trades…"}
      </p>
    );
  const trades = data.trades;
  const args = new URLSearchParams({
    rule: m.model,
    dataset: m.dataset.dataset_id ?? "",
    spread_price: String(m.costs.spread_price),
    slippage_price: String(m.costs.slippage_price),
    fee_per_fill_usd: String(m.costs.fee_per_fill_usd),
    risk_usd: m.sizing.mode === "fixed_risk" ? String(m.sizing.risk_usd) : "",
  });
  const edit = new URLSearchParams(args);
  if (m.dataset.dataset_id) {
    edit.set("first_day", String(m.evaluation.start).slice(0, 10));
    edit.set(
      "last_day",
      new Date(Date.parse(String(m.evaluation.end)) - 1)
        .toISOString()
        .slice(0, 10),
    );
  }
  return (
    <div className="result-page">
      <PageHeader
        eyebrow={
          m.dataset.is_fixture
            ? "SYNTHETIC · WORKFLOW TEST ONLY"
            : "IMPORTED HISTORY · " + r.status
        }
        title={m.instrument_id + " · Backtest"}
        description={String(m.hypothesis ?? m.model)}
        actions={
          <a
            className="button button-primary"
            href={researchExportUrl(id, "export")}
          >
            Export ZIP
          </a>
        }
      />
      <div className="level-key">
        <Link className="button" to={"/studio?" + edit}>
          Edit rule
        </Link>
        {!m.dataset.is_fixture && (
          <Link className="button" to={"/forward?" + args}>
            Set up paper test
          </Link>
        )}
        <Link
          className="button"
          to={"/session-lab?run=" + encodeURIComponent(id)}
        >
          Session report
        </Link>
      </div>
      <p>
        {m.dataset.dataset_id ?? "Sample"} · {String(m.evaluation.start)} →{" "}
        {String(m.evaluation.end)} (exclusive) ·{" "}
        {m.sizing.mode === "fixed_risk"
          ? "USD " + m.sizing.risk_usd + " risk"
          : "One unit"}
      </p>
      {r.status !== "completed" && (
        <p role="alert">{String(r.status_reason ?? r.status)}</p>
      )}
      {trades.length < 30 && (
        <p className="result-note">
          Fewer than 30 trades. Treat this sample as inconclusive.
        </p>
      )}
      <p>
        Spread {m.costs.spread_price} · Slippage {m.costs.slippage_price} · USD{" "}
        {m.costs.fee_per_fill_usd} per fill · Next open · Stop first if both
        levels trade
      </p>
      <div className="result-stats">
        {[
          ["Net USD", usd(r.net_pnl)],
          ["Closed trades", trades.length],
          [
            "Win rate",
            r.win_rate == null ? "—" : (100 * r.win_rate).toFixed(1) + "%",
          ],
          ["Profit factor", usd(r.profit_factor)],
          ["Max closed DD", usd(r.max_closed_drawdown)],
          ["Costs USD", usd(r.total_costs)],
        ].map(([label, v]) => (
          <div key={label}>
            <small>{label}</small>
            <strong>{v}</strong>
          </div>
        ))}
      </div>
      {warning && <p role="alert">{warning}</p>}
      {!trades.length ? (
        <p>
          No completed trades. Check the filters, risk budget and available
          session history.
        </p>
      ) : (
        <>
          <Equity trades={trades} />
          <div className="level-key">
            <button
              className="button"
              disabled={!idx}
              onClick={() => select(idx - 1)}
            >
              Previous
            </button>
            Trade {idx + 1} of {trades.length}
            <button
              className="button"
              disabled={idx + 1 === trades.length}
              onClick={() => select(idx + 1)}
            >
              Next
            </button>
          </div>
          {bars.length > 0 && (
            <Price key={idx} bars={bars} trade={trades[idx]} />
          )}
          <div className="table-scroll" style={{ maxHeight: 400 }}>
            <table className="data-table">
              <thead>
                <tr>
                  {[
                    "Trade",
                    "Entry UTC",
                    "Side",
                    "Session",
                    "Entry",
                    "Exit",
                    "Reason",
                    "Net USD",
                    "Net R",
                  ].map((h) => (
                    <th key={h}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {trades.map((t, i) => (
                  <tr key={i} className={idx === i ? "selected-row" : ""}>
                    <td>
                      <button
                        className="button button-compact"
                        onClick={() => select(i)}
                      >
                        #{i + 1}
                      </button>
                    </td>
                    <td>{t.entry_time}</td>
                    <td>{t.side}</td>
                    <td>{t.session_name}</td>
                    <td>{t.entry_price}</td>
                    <td>{t.exit_price}</td>
                    <td>{t.exit_reason}</td>
                    <td>{usd(t.net_pnl)}</td>
                    <td>{usd(t.net_r)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
