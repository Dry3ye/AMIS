---
title: ADR-004 — Strategy Family Priority
purpose: Architecturally freeze Statistical Arbitrage as P0 strategy module family and the four-family priority stack.
category: Decision Records
tags:
  - adr
  - strategy
  - statistical-arbitrage
  - priority
aliases:
  - ADR-004
created: 2026-08-05
updated: 2026-08-05
status: accepted
adr_number: 4
---

# ADR-004 — Strategy Family Priority

## Purpose

Freeze research and implementation priority so local LLMs and engineers do not scatter effort across unrelated signals.

## Status

**Accepted** — 2026-08-05.

## Context

Operator priority: institutional-grade knowledge and eventual modules for (1) momentum/trend, (2) mean reversion, (3) statistical arbitrage/pairs, (4) risk-parity/vol-targeting—with **statistical arbitrage as the main strategy module**.

[[ADR-001-Platform-Not-Bot]] forbids treating ATOS as “a bot.” The correct interpretation is: Stat Arb is the **primary strategy package** hosted by the OS.

## Decision

1. Priority order: **P0 Stat Arb → P1 Momentum/Trend → P2 Mean Reversion → P3 Risk Parity/Vol Targeting** ([[Priority-Strategy-Families]]).
2. P3 is an **allocation/sizing subsystem**, composable with P0–P2—not a competing directional signal.
3. First production-shaped module target: `strat.statarb.pairs` (cointegration-based pairs) with shared kernel, risk, execution, journal, backtest/replay.
4. Knowledge for all four families is maintained at institutional depth; **implementation order** follows P0 first.
5. SMC/ICT entities remain available as optional features/filters; they do not outrank P0–P3 for roadmap priority unless a hypothesis promotes them under [[Playbook-Promote-Idea-To-Strategy-Module]].

## Consequences

### Positive

- Clear focus for docs, tests, and RAG
- Forces platform completeness around a real institutional strategy class (spreads, hedge ratios, market-neutral risk)

### Negative / costs

- Delays unrelated discretionary/ICT-first automation
- Stat Arb is research-heavy (cointegration, costs, regimes)

### Compliance

- Any “quick EA” that skips cointegration tests / cost model fails review
- AI may not invent live pair trades without deterministic module + risk ([[ADR-002-AI-Is-Not-The-Trader]])

## References

- [[Priority-Strategy-Families]]
- [[Strategy-Family-Statistical-Arbitrage]]
- [[ADR-001-Platform-Not-Bot]]

## Related Notes

- [[Knowledge-MOC-Strategy-Families]]
- [[StatArb-ATOS-Module-Architecture]]
- [[Think-Like-A-Quant]]

## Implementation Notes

Update [[Requirements-System-Boundary]] consumers to cite this ADR for roadmap.

## Future Improvements

- Capacity and universe ADRs per family

## Examples

Sprint planning: Stat Arb pair discovery harness before momentum CTA book.

## AI Summary

Accepted: Stat Arb pairs is P0 module; momentum P1; mean reversion P2; risk parity/vol target P3 as sizing layer; platform not bot.

## Open Questions

None — decision accepted.
