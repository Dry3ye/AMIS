---
title: Strategy Family — Statistical Arbitrage
purpose: Institutional master note for ATOS P0 strategy family—statistical arbitrage and pairs trading.
category: Trading
tags:
  - statistical-arbitrage
  - pairs-trading
  - p0
  - strategy-family
aliases:
  - Stat Arb
  - Pairs Trading Family
  - Strategy-Family-Statistical-Arbitrage
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Strategy Family — Statistical Arbitrage

## Purpose

Define statistical arbitrage (Stat Arb)—especially **cointegration-based pairs trading**—as ATOS’s **P0 primary strategy module family**: institutional theory, implementation pipeline, failure modes, and links into the kernel.

## Summary

### What it is

**Statistical arbitrage** exploits temporary deviations of prices (or spreads) from a statistically estimated equilibrium, expecting **mean reversion of the residual**, not directional prediction of the market. Classic retail/academic gateway: **pairs trading**—long the underperformer and short the outperformer of a cointegrated (or tightly related) pair when the spread widens; flatten when it normalizes.

Gatev, Goetzmann & Rouwenhorst (2006) documented positive historical returns for a simple distance-based relative-value rule; later work often finds **cointegration-based selection** stronger than purely spurious/distance pairs (e.g. Huck & Afawubo). Profitability has compressed over time as the strategy popularized—**costs and execution** dominate retail outcomes.

### Why it is P0 for ATOS

1. Forces real platform features: multi-leg orders, hedge ratios, portfolio/net exposure, spread state machines, rigorous research hygiene
2. Naturally **market-neutral-ish** (beta to market reduced—not magically zero)
3. Teaches institutional quant discipline (stationarity, walk-forward, multiple testing)
4. Operator-designated **main strategy module** ([[ADR-004-Strategy-Family-Priority]])

### Core pipeline (institutional)

```text
Universe → Pre-selection → Cointegration / residual tests
    → Hedge ratio + spread construction
    → OU / z-score signals + stops + time stops
    → Vol-targeted sizing ([[Strategy-Family-Risk-Parity-Vol-Targeting]])
    → Risk engine (gross, net, per-leg, correlation break)
    → Dual-leg execution + reconcile
    → Journal / analytics / cointegration re-test schedule
```

### Knowledge map (this family)

| Topic | Note |
| --- | --- |
| Theory | [[Cointegration-Engle-Granger-Johansen]] |
| Pair discovery | [[Pairs-Selection-and-Preselection]] |
| Spread | [[Spread-Construction-and-Hedge-Ratio]] |
| Signals | [[StatArb-ZScore-Trading-Rules]] |
| Distance method | [[Distance-Method-Pairs-Gatev]] |
| Risk & costs | [[StatArb-Risk-Execution-Costs]] |
| Module design | [[StatArb-ATOS-Module-Architecture]] |
| Universe / MT5 | [[StatArb-Universe-and-Broker-Constraints]] |
| Hypothesis template | [[StatArb-Hypothesis-Template]] |
| OU link | [[OU-Process-and-Half-Life]] |

### Edge taxonomy label

Primary: **relative-value / security-specific shock mean reversion** under a common trend (cointegration). Secondary risks: correlation breakdown, crowing, borrow/short constraints, execution lag.

### Explicit non-claims

- Not risk-free arbitrage
- Cointegration can break (structural change)
- Retail MT5 CFD “pairs” ≠ institutional cash equity pairs with hard-to-borrow inventory
- High-frequency pair scalping usually dies to costs

## References

- Engle & Granger (1987) — cointegration
- Johansen (1988/1991) — VECM / rank tests
- Gatev, Goetzmann & Rouwenhorst (2006) — pairs trading empirical rule
- Vidyamurthy (2004) — pairs trading / relative value
- Hudson & Thames — cointegration for pairs overview
- [[Priority-Strategy-Families]]
- [[Think-Like-A-Quant]]

## Related Notes

- [[ADR-004-Strategy-Family-Priority]]
- [[Knowledge-MOC-Strategy-Families]]
- [[ATOS-System-Kernel]]
- [[Core-Step-Pipeline]]
- [[Engine-Research-Risk]]
- [[Engine-Research-Execution]]
- [[Strategy-Family-Mean-Reversion]]
- [[Strategy-Family-Risk-Parity-Vol-Targeting]]

## Implementation Notes

Implement as `strat.statarb.pairs` emitting **paired intents** (two legs, linked `pair_id`, hedge ratio, target residual z). Never two independent discretionary legs without a spread state machine.

## Future Improvements

- Basket / Eigenportfolios / PCA stat arb
- Kalman hedge ratios
- Copula-based pairs

## Examples

SPY–IVV style highly cointegrated ETF pairs illustrate mechanics; ATOS must validate **tradable** universe on its broker ([[StatArb-Universe-and-Broker-Constraints]]).

## AI Summary

Stat Arb/pairs is ATOS P0 module family: cointegrated spread mean reversion, institutional pipeline from selection through dual-leg execution; not risk-free; costs and cointegration breaks kill naive bots.

## Open Questions

- First live universe class on MT5 (see universe note)
- Gross exposure cap defaults for demo
