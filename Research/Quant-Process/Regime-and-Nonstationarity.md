---
title: Regime and Nonstationarity
purpose: Define how ATOS treats market regimes and nonstationarity in research, evaluation, and risk.
category: Research
tags:
  - research
  - regime
  - nonstationarity
  - protocol
  - quant
aliases:
  - Regime and Nonstationarity
  - Regime-and-Nonstationarity
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Regime and Nonstationarity

## Purpose

Define how ATOS treats market regimes and nonstationarity — markets do not repeat identically, and every hypothesis must state its regime assumptions and kill criteria.

## Summary

Per [[Think-Like-A-Quant]] principle #6: regimes exist; stationarity is an assumption, not a fact. A hypothesis that "worked" in one regime has no free pass in the next.

### Core principles

1. **Regime is a declared assumption** — every hypothesis states its regime conditions (e.g., ranging vs trending, volatility band, correlation environment) and how regime is measured.
2. **Regime-aware evaluation** — report performance per regime where feasible, not only aggregate ([[Walk-Forward-and-OOS]]).
3. **Kill criteria on regime** — pre-declare: if the market leaves the hypothesis's regime for N bars/weeks, what happens? Pause? Reduce size? Kill?
4. **Nonstationarity budget** — assume the edge decays; re-confirmation cadence is part of the research plan, not an afterthought.

### P0 regime classification (simple)

| Regime | Definition (P0) | Example |
| --- | --- | --- |
| **Ranging** | Low ADX / mean-reverting price | ADX < 20 on M15 |
| **Trending** | High ADX / directional price | ADX > 25 on M15 |
| **Volatility regime** | ATR percentile band | ATR_14 above/below rolling median |
| **Correlation regime** | Average pairwise correlation (stat arb) | Market-neutral valid when correlation stable |

### What this means for research

- A hypothesis without a regime clause is incomplete ([[Hypothesis-First-Research]]).
- Backtests should report regime composition of the sample.
- Risk engine may consume regime state (e.g., reduce size in high-vol regime) — deterministic and configurable ([[Engine-Research-Risk]]).

## References

- [[Think-Like-A-Quant]]
- [[Hypothesis-First-Research]]
- [[Walk-Forward-and-OOS]]
- [[ATOS-Constitution]] §PROJECT PHILOSOPHY

## Related Notes

- [[Hypothesis-First-Research]]
- [[Walk-Forward-and-OOS]]
- [[Overfitting-and-Multiple-Testing]]
- [[Quant-Research-to-Production-Loop]]
- [[Playbook-Quant-Daily-Research]]
- [[Engine-Research-Risk]]
- [[Fair-Value-Gap-Domain-Entity]]

## Implementation Notes

- Regime detection is a deterministic, configurable module — not an AI decision.
- Regime classification should be available to research tooling and the risk engine.

## Future Improvements

- Regime detection research note (methods, robustness, lag).
- Regime-aware fill/cost modeling.

## Examples

**Compliant:** "FVG mean-reversion hypothesis valid in ranging XAUUSD M15 (ADX < 20); kill if ADX > 25 sustained for 20 bars; halve size if ATR_14 > 1.5× median."

**Non-compliant:** "This strategy works on gold." (no regime, no kill criteria)

## AI Summary

Regimes and nonstationarity are assumed; hypotheses must declare regime conditions, report regime-aware performance, and pre-declare regime kill criteria.

## Open Questions

- Which regime features become domain entities in the kernel (deferred to trading-domain research).