---
title: Spread Construction and Hedge Ratio
purpose: Define how ATOS builds tradable spreads and hedge ratios for pairs modules.
category: Research
tags:
  - hedge-ratio
  - spread
  - statistical-arbitrage
aliases:
  - Hedge Ratio
  - Spread Construction
  - Spread-Construction-and-Hedge-Ratio
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Spread Construction and Hedge Ratio

## Purpose

Specify institutional methods to construct the residual/spread that Stat Arb actually trades.

## Summary

### Common spread definitions

| Form | Formula (conceptual) | Notes |
| --- | --- | --- |
| Price spread | \(y - \gamma x\) | EG residual |
| Log spread | \(\log y - \gamma \log x\) | Scale-friendlier |
| Ratio | \(y/x\) | Simple; not always stationary |
| Dollar-neutral | notionals matched | Risk view differs from β-hedge |
| Beta-hedge | OLS / rolling / Kalman \(\gamma\) | Cointegration vector |

### Hedge ratio estimation

1. **Static OLS** on formation window (EG)
2. **Rolling OLS** — adapts; more turnover
3. **Johansen vector** — normalized loadings
4. **Kalman filter** — time-varying γ (advanced; more params)

Pin method in hypothesis; changing γ estimator = new `hypothesis_id` version.

### Tradable integers

Brokers deal in lots/shares. Unrounded γ is research; execution uses **lot-rounded** hedges and tracks residual **implementation shortfall** vs ideal spread.

### Domain entity (ATOS)

`PairSpread` entity: `pair_id`, legs, γ, residual series stats, half-life, z, state (`flat|long_spread|short_spread`), cointegration_status, last_retest_ts—aligned with [[Canonical-Event-Model]] / Cache.

## References

- [[Cointegration-Engle-Granger-Johansen]]
- [[StatArb-ZScore-Trading-Rules]]
- Vidyamurthy (2004)

## Related Notes

- [[Strategy-Family-Statistical-Arbitrage]]
- [[StatArb-ATOS-Module-Architecture]]
- [[OU-Process-and-Half-Life]]

## Implementation Notes

Store both ideal residual and executed residual for TCA/journal.

## Future Improvements

- Orthogonalization vs market factor (residualize each leg)

## Examples

γ=1.37 research → trade 10 lots A vs 14 lots B; log residual z computed on executable notionals.

## AI Summary

Spread = hedged residual; γ method is part of the hypothesis; lot rounding is first-class; track PairSpread entity state.

## Open Questions

- Default to log vs raw prices for FX CFDs on MT5
