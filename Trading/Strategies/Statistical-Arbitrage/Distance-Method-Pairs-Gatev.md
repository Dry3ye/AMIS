---
title: Distance Method Pairs — Gatev
purpose: Document the classic SSD distance pairs method as baseline and contrast with cointegration.
category: Research
tags:
  - gatev
  - distance-method
  - pairs-trading
aliases:
  - Gatev Pairs
  - Distance-Method-Pairs-Gatev
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Distance Method Pairs — Gatev

## Purpose

Capture the seminal empirical pairs rule (Gatev, Goetzmann, Rouwenhorst 2006) as a **baseline** ATOS can reproduce for research hygiene—then compare to cointegration-based P0.

## Summary

### Method (conceptual)

1. **Formation period:** normalize prices; compute sum of squared deviations (SSD) between pairs; select top pairs with minimal distance
2. **Trading period:** when distance/spread diverges beyond a threshold, long loser / short winner; unwind at convergence or period end
3. Roll formation/trading windows through history

### Why it matters

- Academically influential evidence that relative-value rules earned returns historically
- Simple, low degrees of freedom—good **null** against fancier models
- Does **not** guarantee cointegration; can trade spurious closeness

### ATOS use

- Research harness: implement Gatev-style baseline under same cost model as cointegration module
- Promotion: prefer cointegration P0 for economic residual interpretation, but report both
- Never claim superiority without [[Walk-Forward-and-OOS]] on **your** universe/costs

## References

- Gatev, E., Goetzmann, W., Rouwenhorst, K. (2006). *Pairs Trading: Performance of a Relative-Value Arbitrage Rule.* Review of Financial Studies.
- Do & Faff — subsequent profitability studies
- [[Pairs-Selection-and-Preselection]]

## Related Notes

- [[Cointegration-Engle-Granger-Johansen]]
- [[Strategy-Family-Statistical-Arbitrage]]
- [[Cost-Aware-Evaluation]]

## Implementation Notes

Baseline module ID suggestion: `strat.statarb.distance.gatev.v1` (research); production priority remains cointegration pairs.

## Future Improvements

- Replication study note with ATOS data once catalog exists

## Examples

Top 20 SSD pairs in liquid ETF universe each year → trade next 6 months → equal risk per pair.

## AI Summary

Gatev distance pairs = classic empirical baseline; use for comparison; cointegration remains ATOS P0 production path.

## Open Questions

None.
