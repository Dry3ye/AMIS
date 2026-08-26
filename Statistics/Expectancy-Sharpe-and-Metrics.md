---
title: Expectancy Sharpe and Metrics
purpose: Define a practical metrics stack for ATOS research and analytics engines.
category: Statistics
tags:
  - metrics
  - sharpe
  - statistics
aliases:
  - Performance Metrics
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Expectancy Sharpe and Metrics

## Purpose

Separate **model diagnostics**, **signal diagnostics**, and **strategy outcomes** so researchers do not overfit simulator quirks.

## Summary

### Three layers (ML4T-inspired)

1. **Model/signal** — does the feature predict the label / direction better than chance?
2. **Signal quality** — turnover, stability, horizon alignment
3. **Strategy outcomes** — net PnL, expectancy, Sharpe/Sortino, max DD, Calmar, profit factor—**after costs**

### Core metrics glossary

| Metric | Use |
| --- | --- |
| Expectancy (R) | Per-trade edge |
| Win rate | Incomplete alone |
| Payoff ratio | AvgWin/AvgLoss |
| Sharpe | Return/vol (haircut for multiple testing) |
| Max DD | Survival |
| Turnover | Cost sensitivity |
| WFE | Walk-forward efficiency screen |

### Sample size

Few trades ⇒ wide uncertainty. Prefer confidence intervals / bootstrap later; do not promote on n=20 miracles ([[Overfitting-and-Multiple-Testing]]).

## References

- [ML4T — metric layers](https://www.ml4trading.io/third-edition/chapters/06_strategy_definition/)
- [[Cost-Aware-Evaluation]]

## Related Notes

- [[Walk-Forward-and-OOS]]
- [[Position-Sizing-and-Expectancy]]
- [[Think-Like-A-Quant]]

## Implementation Notes

Analytics engine should compute this stack per `run_id` and per `hypothesis_id`.

## Future Improvements

- Deflated Sharpe literature note
- Bootstrap CI helpers

## Examples

High Sharpe, tiny n, huge turnover → suspicious; demand more OOS trades.

## AI Summary

Use layered metrics; emphasize net expectancy and DD; distrust low-n high-Sharpe mirages.

## Open Questions

- Minimum trade count gate for promotion
