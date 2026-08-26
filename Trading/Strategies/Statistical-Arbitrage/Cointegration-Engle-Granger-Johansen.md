---
title: Cointegration — Engle-Granger and Johansen
purpose: Institutional theory note on cointegration tests used for ATOS pairs trading.
category: Research
tags:
  - cointegration
  - engle-granger
  - johansen
  - statistical-arbitrage
aliases:
  - Cointegration
  - Engle-Granger
  - Johansen Test
  - Cointegration-Engle-Granger-Johansen
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Cointegration — Engle-Granger and Johansen

## Purpose

Provide institutional-grade understanding of cointegration so ATOS pair selection is economically and statistically coherent—not correlation shopping.

## Summary

### Intuition

Two (or more) price series can each be non-stationary (random-walk-like) yet a **linear combination** is stationary. That combination is the **spread** / residual. Shocks that push the spread away tend to mean-revert if the cointegrating relationship holds.

**Correlation ≠ cointegration.** Correlated assets can wander apart permanently. Cointegration asserts a long-run equilibrium.

### Engle–Granger (1987) — bivariate workhorse

1. Regress \(y_t = \mu + \gamma x_t + r_t\) (or reverse)
2. Test residual \(r_t\) for unit root (ADF / PP)
3. If residual stationary → evidence of cointegration; \(\gamma\) is hedge ratio candidate

**Pros:** Simple, interpretable, fast.  
**Cons:** Sensitive to which variable is dependent; bivariate only; single equation.

### Johansen (1988/1991) — VECM / rank

Fits a Vector Error Correction Model; examines rank of impact matrix \(\Pi\):

- Rank 0: no cointegration
- Rank 1: one cointegrating vector (typical pairs case)
- Higher rank: multiple equilibria (baskets)

**Pros:** Treats variables symmetrically; extends to \(N>2\); trace & max-eigenvalue stats.  
**Cons:** Heavier; lag length and deterministic terms (const/trend) matter; easy to misuse.

### Institutional practice notes

- Pre-specify lag selection (AIC/BIC/HQ) and deterministic case **in protocol**, not after seeing PnL
- Rolling / walk-forward re-tests: relationships **die**
- Multiple testing: scanning thousands of pairs inflates false cointegrations ([[Overfitting-and-Multiple-Testing]], [[Pairs-Selection-and-Preselection]])
- Prefer economic relatedness (same sector, share class, ETF duplicates) as a prior—Vidyamurthy / APT-style motivation

### Error-correction view

If cointegrated, at least one leg adjusts when spread is wide (VECM). Half-life of residual ([[OU-Process-and-Half-Life]]) informs holding period and time stops.

## References

- Engle, R. & Granger, C. (1987)
- Johansen, S. (1988, 1991, 1995)
- [Hudson & Thames — Cointegration for pairs](https://hudsonthames.org/an-introduction-to-cointegration/)
- Chan, E. (2013) — algorithmic trading texts covering Johansen/VECM
- [[Strategy-Family-Statistical-Arbitrage]]

## Related Notes

- [[Spread-Construction-and-Hedge-Ratio]]
- [[Pairs-Selection-and-Preselection]]
- [[Distance-Method-Pairs-Gatev]]
- [[StatArb-Hypothesis-Template]]
- [[Walk-Forward-and-OOS]]

## Implementation Notes

Research harness must pin: test type, p-value / critical value rule, lookback, min half-life, max half-life, re-test cadence. Log all in run manifest.

## Future Improvements

- Phillips–Ouliaris; structural break cointegration (Gregory–Hansen)
- Fractional cointegration research note

## Examples

ETF twins (e.g. same-index trackers) often cointegrate for long stretches; still re-test—fee/tracking differences and corporate actions matter.

## AI Summary

Cointegration = stationary linear combo of nonstationary prices; EG for simple pairs; Johansen for symmetry/baskets; rolling re-test and multiple-testing control are mandatory.

## Open Questions

- ATOS default: EG vs Johansen for bivariate P0 (recommendation: EG for speed + Johansen confirmation on promote)
