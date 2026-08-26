---
title: Strategy Family — Statistical Arbitrage
purpose: Define the P0 Statistical Arbitrage strategy family: cointegration-based pairs, spreads, hedge ratios, and research scope.
category: Research
tags:
  - strategy
  - statistical-arbitrage
  - pairs
  - cointegration
  - p0
aliases:
  - Strategy Family Statistical Arb
  - Stat Arb Family
  - Strategy-Family-Statistical-Arb
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Strategy Family — Statistical Arbitrage

## Purpose

Define the **P0** Statistical Arbitrage family per [[ADR-004-Strategy-Family-Priority]] — the primary institutional strategy package ATOS will research and host first.

## Summary

Statistical Arbitrage (Stat Arb) exploits statistical relationships between related instruments: cointegrated pairs, spread mean-reversion, and relative-value mispricings, aiming for **market-neutral** returns independent of broad market direction.

### Core concepts

| Concept | Definition |
| --- | --- |
| **Cointegration** | A stationary long-run relationship between two (or more) non-stationary price series. |
| **Spread / residual** | The stationary combination z_t = P1_t − β·P2_t (or log-prices), where β is the hedge ratio. |
| **Hedge ratio (β)** | Estimated via OLS / Johansen; stabilizes the spread. |
| **Z-score entry** | Enter when the spread deviates (e.g., |z| > 2); exit on reversion (z ≈ 0). |
| **Half-life of mean reversion** | Timescale of spread reversion (OU process); drives holding horizon. |
| **Pairs vs baskets** | Pairs = 2 instruments; baskets/factor models = many instruments. |

### Why Stat Arb for P0

- **Market-neutral** by construction — less exposed to regime direction ([[Regime-and-Nonstationarity]]).
- **Institutional-grade complexity** — forces the full platform surface: data, research, risk, execution, journal, replay, backtest ([[ADR-001-Platform-Not-Bot]]).
- **Testable hypotheses** — cointegration tests, spread stationarity, cost-aware edge ([[Hypothesis-First-Research]], [[Cost-Aware-Evaluation]]).

### First module target: `strat.statarb.pairs`

Cointegration-based pairs trading:

1. **Universe & pair selection** — liquid correlated instruments (e.g., majors, indices).
2. **Cointegration screening** — ADF on spread / Johansen test; stable β.
3. **Entry/exit rules** — z-score thresholds, time-based exits, kill on spread explosion.
4. **Sizing** — volatility-targeted, risk-limited ([[Position-Sizing-and-Expectancy]], [[Engine-Research-Risk]]).
5. **Cost model** — spread, commission, slippage per leg ([[Cost-Aware-Evaluation]]).

### Research requirements before promotion

- Hypothesis note with mechanism + regime clause ([[Hypothesis-First-Research]], [[Regime-and-Nonstationarity]]).
- Sealed OOS / walk-forward validation ([[Walk-Forward-and-OOS]]).
- Cost sensitivity analysis ([[Cost-Aware-Evaluation]]).
- Kill criteria, including spread-explosion protection.
- Module documentation + tests per constitution standards.

## References

- [[ADR-004-Strategy-Family-Priority]]
- [[Priority-Strategy-Families]]
- [[StatArb-ATOS-Module-Architecture]]
- [[ATOS-Constitution]] §END GOAL

## Related Notes

- [[Priority-Strategy-Families]]
- [[StatArb-ATOS-Module-Architecture]]
- [[Knowledge-MOC-Strategy-Families]]
- [[Quant-Research-to-Production-Loop]]
- [[Playbook-Promote-Idea-To-Strategy-Module]]
- [[Position-Sizing-and-Expectancy]]
- [[Regime-and-Nonstationarity]]

## Implementation Notes

- No `strat.statarb.pairs` implementation until the module documentation + requirements meet constitution standards.
- Research live in `Research/Quant-Process/` and `Research/Quant/` links back here.

## Future Improvements

- Baskets / factor-model Stat Arb (beyond pairs).
- Cross-sectional and sector-neutral variants.
- Capacity analysis per universe.

## Examples

**Pairs flow:** XAUUSD vs XAGUSD cointegrated → estimate β → spread z > 2 → long XAU/short XAG (hedge ratio applied) → exit at z ≈ 0.

**Non-compliant:** "Buy gold, sell silver when they look far apart" — no cointegration test, no β, no cost model, no kill criteria.

## AI Summary

P0 Stat Arb family = market-neutral cointegration-based pairs trading, research-heavy, forcing the full platform surface; first module `strat.statarb.pairs` with strict promotion gates.

## Open Questions

- Initial pair universe for research (majors vs indices vs cross-asset) — to be set in Stat Arb requirements.