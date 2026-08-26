---
title: Priority Strategy Families
purpose: Define the four institutional strategy families and their implementation priority per ADR-004.
category: Research
tags:
  - strategy
  - priority
  - statistical-arbitrage
  - momentum
  - mean-reversion
  - risk-parity
aliases:
  - Strategy Family Priority
  - Priority-Strategy-Families
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Priority Strategy Families

## Purpose

Define the four institutional strategy families ATOS will research and host, with implementation priority frozen by [[ADR-004-Strategy-Family-Priority]].

## Summary

ATOS hosts strategy **families** as replaceable module packages. The implementation priority and knowledge depth is:

| Priority | Family | Core idea | First module target |
| --- | --- | --- | --- |
| **P0** | [[Strategy-Family-Statistical-Arb|Statistical Arbitrage]] | Market-neutral relative-value: cointegrated pairs, spreads, hedge ratios | `strat.statarb.pairs` |
| **P1** | Momentum / Trend | Directional continuation: trend filters, breakouts, momentum factor | TBD |
| **P2** | Mean Reversion | Contrarian equilibrium: overextension, FVG fills, z-score reversion | TBD |
| **P3** | Risk Parity / Vol Targeting | **Allocation/sizing layer**, not a directional signal; composes with P0–P2 | Sizing module |

### Key distinctions

- **P0–P2** are directional/relative-value signal families.
- **P3** is an allocation/sizing subsystem that sits above P0–P2 ([[Engine-Research-Risk]], [[Position-Sizing-and-Expectancy]]).
- SMC/ICT entities ([[Fair-Value-Gap-Domain-Entity]]) remain optional features/filters; they do not outrank P0–P3 unless a hypothesis promotes them ([[Playbook-Promote-Idea-To-Strategy-Module]]).

### Knowledge vs implementation

- Knowledge for all four families is maintained at institutional depth.
- Implementation order follows P0 first: Stat Arb pairs with the full platform surface (kernel, risk, execution, journal, backtest/replay).

## References

- [[ADR-004-Strategy-Family-Priority]]
- [[Strategy-Family-Statistical-Arb]]
- [[ATOS-Constitution]] §END GOAL
- [[Requirements-System-Boundary]]

## Related Notes

- [[Strategy-Family-Statistical-Arb]]
- [[Knowledge-MOC-Strategy-Families]]
- [[StatArb-ATOS-Module-Architecture]]
- [[Quant-Research-to-Production-Loop]]
- [[Playbook-Promote-Idea-To-Strategy-Module]]
- [[Fair-Value-Gap-Domain-Entity]]
- [[Position-Sizing-and-Expectancy]]

## Implementation Notes

- Any "quick EA" that skips family-level knowledge or platform completeness fails review ([[ADR-001-Platform-Not-Bot]]).
- Sprint planning routes to P0 Stat Arb first.

## Future Improvements

- Capacity and universe ADRs per family.
- Family-level MOC expansion for P1–P3.

## Examples

Sprint 1: Stat Arb pair-discovery harness. Sprint 5: first `strat.statarb.pairs` module with risk + replay.

## AI Summary

Four families: P0 Stat Arb (pairs), P1 Momentum, P2 Mean Reversion, P3 Risk Parity/Vol Targeting as a sizing layer — implementation follows P0 first, knowledge kept for all.

## Open Questions

- Whether P3 sizing later becomes a cross-family risk service (deferred to allocation research).