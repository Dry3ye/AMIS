import { useId } from "react";
import type { JournalEntry } from "../types";
import { number, percent, signed } from "../format";
import { EmptyState } from "./UI";

export function OutcomeChart({ summaries }: { summaries: JournalEntry[] }) {
  const gradientId = useId().replace(/:/g, "");
  const points = summaries.filter((item) => typeof item.total_pnl === "number" && Number.isFinite(item.total_pnl));
  if (!points.length) {
    return <EmptyState title="Your research starts here" description="Run a backtest to see recorded outcomes here." action={{ label: "Run a backtest", to: "/backtest" }} />;
  }

  const width = 740;
  const height = 230;
  const left = 51;
  const right = 18;
  const top = 14;
  const bottom = 29;
  const values = points.map((item) => item.total_pnl as number);
  let min = Math.min(0, ...values);
  let max = Math.max(0, ...values);
  const range = max - min || 1;
  min -= range * 0.1;
  max += range * 0.1;
  const x = (index: number) => points.length === 1
    ? (left + width - right) / 2
    : left + (index / (points.length - 1)) * (width - left - right);
  const y = (value: number) => top + ((max - value) / (max - min)) * (height - top - bottom);
  const line = values.map((value, index) => `${index === 0 ? "M" : "L"} ${x(index)} ${y(value)}`).join(" ");
  const baseline = y(0);
  const area = `${line} L ${x(points.length - 1)} ${baseline} L ${x(0)} ${baseline} Z`;
  const precision = Math.max(Math.abs(min), Math.abs(max)) < 10 ? 2 : 0;
  const ticks = [0, 1, 2, 3, 4];
  const labelIndexes = [...new Set([0, Math.floor((points.length - 1) / 2), points.length - 1])];

  return (
    <div className="outcome-chart">
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`Net P&L for ${points.length} journalled ${points.length === 1 ? "run" : "runs"}, oldest to newest`} preserveAspectRatio="none">
        <defs>
          <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#50e1bb" stopOpacity="0.20" />
            <stop offset="100%" stopColor="#50e1bb" stopOpacity="0.005" />
          </linearGradient>
        </defs>
        {ticks.map((tick) => {
          const value = max - (tick / 4) * (max - min);
          const position = y(value);
          return <g key={tick}>
            <line x1={left} x2={width - right} y1={position} y2={position} className="chart-grid-line" />
            <text x={left - 10} y={position + 3} textAnchor="end" className="chart-axis-label">{number(value, precision)}</text>
          </g>;
        })}
        <line x1={left} x2={width - right} y1={baseline} y2={baseline} className="chart-zero-line" />
        {points.length > 1 && <><path d={area} fill={`url(#${gradientId})`} /><path d={line} className="chart-line" /></>}
        {points.map((point, index) => <circle key={point.entry_id} cx={x(index)} cy={y(values[index])} r={index === points.length - 1 ? 5 : 3.5} className="chart-point">
          <title>{point.run_id}: {signed(point.total_pnl)} P&amp;L units</title>
        </circle>)}
        {labelIndexes.map((index) => <text key={index} x={x(index)} y={height - 5} textAnchor="middle" className="chart-axis-label">#{String(index + 1).padStart(2, "0")}</text>)}
      </svg>
    </div>
  );
}

export function WinRateRing({ summary }: { summary: JournalEntry | null }) {
  if (!summary || summary.win_rate == null || !summary.total_trades) {
    return <EmptyState title="No trade data yet" description="A completed, journalled backtest will appear here." />;
  }
  const rate = Math.max(0, Math.min(1, summary.win_rate));
  const wins = Math.round(rate * summary.total_trades);
  const other = summary.total_trades - wins;
  const radius = 61;
  const circumference = 2 * Math.PI * radius;
  return (
    <div className="ring-layout">
      <div className="ring-visual">
        <svg viewBox="0 0 160 160" role="img" aria-label={`Win rate ${percent(summary.win_rate)} from ${summary.total_trades} trades`}>
          <circle cx="80" cy="80" r={radius} className="ring-track" />
          <circle cx="80" cy="80" r={radius} className="ring-value" strokeDasharray={`${circumference * rate} ${circumference}`} transform="rotate(-90 80 80)" />
        </svg>
        <div className="ring-center"><strong>{percent(summary.win_rate)}</strong><span>WIN RATE</span></div>
      </div>
      <div className="ring-legend">
        <div><span className="legend-key"><i className="legend-dot positive" /> Winning trades</span><strong>{wins}</strong></div>
        <div><span className="legend-key"><i className="legend-dot negative" /> Other trades</span><strong>{other}</strong></div>
        <div className="ring-total"><span>Closed trades</span><strong>{summary.total_trades}</strong></div>
      </div>
    </div>
  );
}

export function TradeBars({ trades }: { trades: JournalEntry[] }) {
  const items = trades.filter((trade) => typeof trade.pnl === "number" && Number.isFinite(trade.pnl)).slice(-8);
  if (!items.length) return <div className="chart-placeholder">No journalled trade results in this sample.</div>;
  const max = Math.max(...items.map((trade) => Math.abs(trade.pnl as number)), 1);
  return (
    <div className="trade-bars" role="img" aria-label={`P&L for ${items.length} recent journal ${items.length === 1 ? "entry" : "entries"}`}>
      {items.map((trade, index) => {
        const value = trade.pnl as number;
        const height = Math.max(3, (Math.abs(value) / max) * 100);
        return <div className="trade-bar-group" key={trade.entry_id} title={`${trade.symbol ?? "Trade"}: ${signed(value)} P&L units`}>
          <div className="trade-bar-half upper">{value > 0 && <span className="trade-bar positive" style={{ height: `${height}%` }} />}</div>
          <div className="trade-bar-half lower">{value <= 0 && <span className="trade-bar negative" style={{ height: `${height}%` }} />}</div>
          <span className="trade-bar-label">{String(index + 1).padStart(2, "0")}</span>
        </div>;
      })}
    </div>
  );
}
