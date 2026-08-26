---
title: Risk of Ruin and Drawdown
purpose: Document drawdown and ruin concepts that should drive ATOS kill switches and capital rules.
category: Trading
tags:
  - drawdown
  - risk-of-ruin
  - risk
aliases:
  - Risk of Ruin
  - Drawdown
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Risk of Ruin and Drawdown

## Purpose

Make path dependency and survival first-class in quant thinking and risk policy design.

## Summary

### Drawdown

Peak-to-trough equity decline. Track max DD, duration, underwater curve in analytics.

### Risk of ruin (intuition)

Probability of hitting a failure threshold given win rate, payoff, and sizing. High frequency × aggressive size ⇒ ruin even with mild edges.

### ATOS mapping

- Daily loss / max DD kill switches ([[Engine-Research-Risk]])
- Strategy-level halt rules in config
- Journal review when DD exceeds expected Monte Carlo band

## References

- [[Position-Sizing-and-Expectancy]]
- [[Engine-Research-Risk]]

## Related Notes

- [[Think-Like-A-Quant]]
- [[Expectancy-Sharpe-and-Metrics]]
- [[Regime-and-Nonstationarity]]

## Implementation Notes

Risk engine reason codes: `DAILY_LOSS_LIMIT`, `MAX_DRAWDOWN_HALT`.

## Future Improvements

- Monte Carlo stress of trade sequence from backtest fills

## Examples

Expected max DD 12% in WF OOS; live hits 18% → investigate regime shift / model break before raising limits.

## AI Summary

Survive first; drawdown and ruin math inform kill switches and size; path matters, not only mean return.

## Open Questions

- Default max DD halt for live v1
