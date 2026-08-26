---
title: Position Sizing and Expectancy
purpose: Define position sizing and expectancy discipline for ATOS risk and research.
category: Trading
tags:
  - risk
  - sizing
  - expectancy
  - position
aliases:
  - Position Sizing and Expectancy
  - Position-Sizing-and-Expectancy
created: 2026-08-05
updated: 2026-08-05
status: active
---

# Position Sizing and Expectancy

## Purpose

Define how ATOS sizes positions from expectancy and risk — the bridge between research edge and live money management.

## Summary

Position sizing converts a research edge into a controlled risk profile. Expectancy quantifies the edge; sizing determines how much of it is deployed per trade.

### Expectancy

Per [[Expectancy-Sharpe-and-Metrics]]:

```
Expectancy (R) = (WinRate × AvgWin) − (LossRate × AvgLoss)
```

- Expressed in R-multiples per trade.
- Must be computed **net of costs** ([[Cost-Aware-Evaluation]]).
- Small samples have wide uncertainty — do not size aggressively on n=20 edges ([[Overfitting-and-Multiple-Testing]]).

### Sizing policies

| Policy | Rule | Use case |
| --- | --- | --- |
| **Fixed fractional (risk %) | Risk a fixed % of equity per trade | Default: `risk_1pct` |
| **Volatility targeting** | Scale size inverse to asset/portfolio volatility | Multi-asset, stat arb |
| **Kelly (fractional)** | f* = edge / odds, halved/throttled | Research reference only; never raw Kelly |
| **Risk parity / vol targeting (P3)** | Allocate risk equally across modules | Cross-strategy allocation layer |

### Sizing in the pipeline

Sizing lives in the **Intent's size policy** ([[Glossary-Intent]]) and is **enforced by the risk engine** ([[Engine-Research-Risk]]). The strategy proposes; the platform validates and enforces:

```
Intent(size_policy=risk_1pct) → RiskEngine validates vs limits → ExecutionPlanner computes qty
```

### Ruin awareness

- Never risk more than a pre-defined max per trade (e.g., 1–2% equity).
- Cap correlated exposure across modules (portfolio limits — [[Engine-Research-Risk]]).
- Drawdown-based kill-switches are deterministic config.

## References

- [[Expectancy-Sharpe-and-Metrics]]
- [[Engine-Research-Risk]]
- [[Core-Step-Pipeline]]
- [[Glossary-Intent]]
- [[ATOS-Constitution]] §PROJECT PHILOSOPHY

## Related Notes

- [[Engine-Research-Risk]]
- [[Core-Step-Pipeline]]
- [[Glossary-Intent]]
- [[Priority-Strategy-Families]]
- [[Knowledge-MOC-Strategy-Families]]
- [[Quant-Research-to-Production-Loop]]
- [[Overfitting-and-Multiple-Testing]]
- [[Cost-Aware-Evaluation]]

## Implementation Notes

- Size policies are declarative config consumed by risk + execution planning.
- No strategy code computes lot size directly; it proposes a policy.

## Future Improvements

- P3 risk-parity allocation engine research note.
- Correlation-aware portfolio limits.

## Examples

**Compliant:** Intent(size_policy=risk_1pct, hypothesis_id=hyp.statarb.xau_xag.v1) → risk validates → planner computes qty for 1% equity risk.

**Non-compliant:** Strategy module hard-codes lot size 5.0 with no relationship to account risk or limits.

## AI Summary

Expectancy quantifies edge (net of costs); sizing converts it to controlled risk via declarative policies enforced by the risk engine; ruin awareness caps per-trade and portfolio risk.

## Open Questions

- Default v1 sizing policy set (proposed: fixed-fractional 1% + vol-target as secondary).