export type Review = {
  stage: "observing" | "excluded" | "watch" | "promoted" | "retired";
  reason: string;
  checked: number;
  passing: number;
  windows: number;
  history_ok: boolean;
  metrics: null | {
    paths: number;
    sample: number;
    net: number;
    double_cost_net: number;
    without_best: number;
    p05_net: number;
    p95_drawdown: number;
    recent: number;
    previous: number;
    loss_fraction: number;
  };
  events: {
    closed: number;
    before: string;
    after: string;
    reason: string;
    at: string;
  }[];
};

export function PaperReview({ result: r }: { result: Review }) {
  const m = r.metrics;
  const stats = m
    ? ([
        ["Net", m.net],
        ["Double costs", m.double_cost_net],
        ["Without best", m.without_best],
        ["5th percentile net", m.p05_net],
        ["95th percentile drawdown", m.p95_drawdown],
        ["Previous 10", m.previous],
        ["Latest 10", m.recent],
      ] as const)
    : [];
  return (
    <div
      style={{
        borderLeft:
          "3px solid " +
          (r.stage === "promoted"
            ? "#6ce5bf"
            : r.stage === "retired"
              ? "#ff9788"
              : "#8da79a"),
        paddingLeft: 14,
        margin: "18px 0",
      }}
    >
      <div className="eyebrow">Paper only · {r.stage}</div>
      <p>{r.reason}</p>
      {r.stage !== "excluded" && (
        <small>
          History {r.history_ok ? "passed" : "failed"} · {r.passing}/{r.windows}{" "}
          profitable included windows ·{" "}
          {r.checked
            ? "Reviewed at " + r.checked + " closes"
            : "First review at 30 closes"}
        </small>
      )}
      {m && (
        <>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  {stats.map(([name]) => (
                    <th key={name}>{name}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                <tr>
                  {stats.map(([name, value]) => (
                    <td key={name}>{value.toFixed(2)}</td>
                  ))}
                </tr>
              </tbody>
            </table>
          </div>
          <small>
            USD · Last {m.sample} trades at review ·{" "}
            {(100 * m.loss_fraction).toFixed(1)}% of {m.paths} resampled paths
            lost money.
          </small>
        </>
      )}
      {r.stage === "retired" && (
        <p>
          Retirement is permanent for this run. Further observations cannot
          restore promotion.
        </p>
      )}
      {r.events.length > 0 && (
        <details>
          <summary>Decision history ({r.events.length})</summary>
          {[...r.events].reverse().map((e) => (
            <p key={e.closed}>
              {e.at} · Trade {e.closed} · {e.before} → {e.after} · {e.reason}
            </p>
          ))}
        </details>
      )}
    </div>
  );
}
