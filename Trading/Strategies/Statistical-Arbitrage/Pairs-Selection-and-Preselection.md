---
title: Pairs Selection and Preselection
purpose: Institutional pair discovery pipeline—reduce search space before cointegration testing.
category: Research
tags:
  - pairs-selection
  - preselection
  - statistical-arbitrage
aliases:
  - Pair Selection
  - Pairs-Selection-and-Preselection
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Pairs Selection and Preselection

## Purpose

Make pair discovery computationally and statistically sane. Exhaustive cointegration on large universes causes combinatorial explosion and false discoveries.

## Summary

### Scale problem

For \(N=500\) names, \(\binom{500}{2}=124{,}750\) pairwise tests. Without preselection and multiplicity control, “significant” pairs appear by chance.

### Institutional pipeline

```text
1. Universe filters (liquidity, session, shortability, spread cost)
2. Economic buckets (sector, country, share-class, ETF family)
3. Distance / correlation / SSD pre-screen (top-K candidates)
4. Cointegration / residual stationarity tests
5. Half-life & hurst / OU diagnostics
6. Cost-aware capacity screen
7. Walk-forward stability of relationship
8. Promote to tradeable pair book with max concurrent pairs
```

### Preselection measures (literature)

Distance (SSD of normalized prices), correlation, rank correlations, and other association metrics are used to shrink candidates before Johansen/EG (see pre-selection studies in statistical methods literature). Preselection **changes** which pairs you find—document the measure; treat it as part of the hypothesis.

### Formation / trading periods (Gatev-style)

Classic design: formation window to select pairs; subsequent trading window to trade; then roll. Do not select and trade on the same in-sample stretch without OOS ([[Evidence-Boundary]]).

### ATOS book limits

- Max pairs in book
- Max gross notional
- Min ADV / max participation
- Blacklist after cointegration break

## References

- Gatev et al. (2006) formation/trading design
- Pre-selection in cointegration-based pairs trading (Stat Methods & Applications, 2023+)
- [[Cointegration-Engle-Granger-Johansen]]
- [[Overfitting-and-Multiple-Testing]]

## Related Notes

- [[Distance-Method-Pairs-Gatev]]
- [[StatArb-Universe-and-Broker-Constraints]]
- [[StatArb-Risk-Execution-Costs]]
- [[Walk-Forward-and-OOS]]

## Implementation Notes

Pair discovery is a **batch research job**, not a hot-path LLM call. Output: versioned `pair_book.json` consumed by the module.

## Future Improvements

- Graph-based clustering for candidate generation
- NLP/sector embeddings as weak prior only

## Examples

Within “US large-cap tech ADR/CFD bucket,” take 20 lowest SSD pairs → EG test → keep half-life between 5–60 trading days.

## AI Summary

Preselect economically and by distance, then cointegration-test; control multiplicity; formation≠trading window; version the pair book.

## Open Questions

- Default top-K and formation length for ATOS lab
