---
title: Stat Arb Risk Execution and Costs
purpose: Institutional risk, execution, and cost controls specific to pairs/stat-arb modules.
category: Research
tags:
  - risk
  - execution
  - costs
  - statistical-arbitrage
aliases:
  - StatArb Risk
  - StatArb-Risk-Execution-Costs
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Stat Arb Risk Execution and Costs

## Purpose

Explain why retail pairs “bots” fail and what ATOS must enforce for institutional-grade pairs trading.

## Summary

### Cost reality

Edge per round-trip is often **small**. Two spreads, slippage on both legs, adverse selection when diverging (you buy weakness/sell strength), and short borrow (equities) destroy paper Sharpe. Evaluate **net of dual-leg costs** ([[Cost-Aware-Evaluation]]).

### Execution risks unique to pairs

| Risk | Mitigation |
| --- | --- |
| Legging risk | Aim near-simultaneous; define max incompleteness time; abort/unwind policies |
| Partial fills | Residual hedge ratio drift; re-hedge rules |
| Crossed markets / requotes (MT5) | Limit vs market policy; reject codes |
| Correlation/cointegration break | Hard z-stop; re-test fail → flatten |
| Crowding | Capacity limits; reduce when divergence is “news” not noise |

### Risk limits (examples)

- Max gross leverage / notional
- Max net directional beta proxy
- Max loss per pair / per day
- Max concurrent pairs
- Kill switch flattens **all legs** of active pairs ([[Engine-Research-Risk]])

### Sizing

Prefer **volatility targeting on the residual** or equal risk per pair ([[Strategy-Family-Risk-Parity-Vol-Targeting]], [[Position-Sizing-and-Expectancy]]) rather than equal lots.

### TCA

Log: intended γ, executed γ, residual slip, time-to-complete two-leg, opportunity cost if aborted.

## References

- [[Engine-Research-Risk]]
- [[Engine-Research-Execution]]
- [[StatArb-ZScore-Trading-Rules]]
- Empirical pairs literature stressing transaction costs

## Related Notes

- [[StatArb-ATOS-Module-Architecture]]
- [[StatArb-Universe-and-Broker-Constraints]]
- [[Risk-of-Ruin-and-Drawdown]]

## Implementation Notes

Execution control must understand `pair_order` parent with two children—OMS concept from [[Engine-Research-Execution]].

## Future Improvements

- Smart order types for CFD pairs
- Borrow fee model when equities available

## Examples

If second leg not filled within T seconds → cancel both / market-flatten per policy `pairs.incomplete_leg`.

## AI Summary

Pairs die on costs and legging; enforce dual-leg risk, residual vol sizing, break stops, and TCA; flatten both legs on kill.

## Open Questions

- Default incomplete-leg timeout for MT5
