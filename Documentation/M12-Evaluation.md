# M12 · Paper strategy evaluation

Open **Forward Lab** and start an [M11 experiment](M11-Forward.md). Each new candle batch updates its assessment in the same SQLite transaction as the paper ledger. For older runs, including stopped ones, click **Evaluate saved run** to calculate the history from stored results. No schema migration or additional service is required.

## How paper-v1 makes decisions

The assessment belongs to one experiment. It never changes Studio definitions, risk limits, feed state or broker permissions. Promotion means the experiment passed this research screen. Retirement leaves the simulator collecting observations for comparison until recording stops. A new experiment starts its own record.

The first assessment occurs at 30 closed paper trades, then every 10. Only the latest 60 closed trades at that checkpoint enter the robustness tests. A catch-up batch processes each crossed checkpoint in sequence. The main paper row may show newer closes than the last assessment. Decisions use simulated exit times, which can precede data receipt.

| Stage | Condition |
| --- | --- |
| Excluded | History is marked synthetic or fixture |
| Observing | Fewer than 30 closed trades |
| Retired | Both of the most recent two non-overlapping ten-trade blocks lost money at a checkpoint. This is permanent for the run |
| Watch | Latest ten trades are flat or negative, or a qualification check fails |
| Promoted | All checks pass. A subsequent failure returns the experiment to watch or retires it |

History must have at least 30 closed trades, positive total and gated net P&L, and a strict majority of all post-training windows both included and profitable. Failed historical checks persist because the baseline is frozen.

The paper sample must stay profitable after separately removing its best trade and deducting the recorded spread, slippage and fees a second time. These are fixed-fill accounting shocks. They cannot model changed entries, missed fills or unrecorded costs. Amounts are evaluated in USD rounded to cents.

A deterministic Monte Carlo test generates 500 paths of the same length as the sample. Each path draws circular blocks of five consecutive trade results with replacement, using seed 12012. The 25th smallest final net must be positive. The dashboard also shows the 475th smallest peak-to-trough closed-equity drawdown and the fraction of paths ending below zero. These describe resampled outcomes under the observed conditions. They cannot estimate unseen market regimes or correct for repeated strategy selection.

## Audit

Expand **Decision history** to see every change. The run detail endpoint returns `paper.evaluation` with policy version, latest diagnostics and transition metrics. Use `POST /api/v1/forward/{id}/evaluate` with `X-AMIS-Research: 1` to recompute a saved assessment. Appends reject changes to previously assessed trades. A stopped run remains stopped.

The thresholds are starting assumptions for research. Check feed gaps, costs, sample size and instrument conventions before interpreting the results. A positive screen does not establish profitability.
