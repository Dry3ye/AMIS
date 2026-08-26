---
title: Priority Strategy Families
purpose: Freeze institutional priority order for ATOS strategy-module research and implementation—Statistical Arbitrage first.
category: Trading
tags:
  - strategy
  - priority
  - moc
  - institutional
aliases:
  - Strategy Priorities
  - Priority Strategies
created: 2026-08-05
updated: 2026-08-05
status: accepted
---

# Priority Strategy Families

## Purpose

Declare which systematic strategy families are ATOS’s research and module-delivery priorities, with **Statistical Arbitrage / pairs** as the primary strategy module family (the “main bot” in colloquial terms—implemented as a **platform-hosted module**, not as ATOS itself becoming a bot per [[ADR-001-Platform-Not-Bot]]).

## Summary

| Priority | Family | Role | Master note |
| --- | --- | --- | --- |
| **P0** | Statistical Arbitrage / Pairs | **Primary strategy module** | [[Strategy-Family-Statistical-Arbitrage]] |
| **P1** | Momentum / Trend-following | Core CTA-style sleeve | [[Strategy-Family-Momentum-Trend-Following]] |
| **P2** | Mean Reversion (single-name / ETF) | Regime-filtered sleeve | [[Strategy-Family-Mean-Reversion]] |
| **P3** | Risk Parity / Vol Targeting | **Allocation layer** (not a signal) | [[Strategy-Family-Risk-Parity-Vol-Targeting]] |

### Platform framing (critical)

- ATOS remains a [[Glossary-Trading-Operating-System|Trading OS]].
- “Main bot” = first-class **strategy package** `strat.statarb.*` running on [[ATOS-System-Kernel]].
- P3 (risk parity / vol targeting) sizes and stabilizes sleeves; it does not replace P0–P2 signals.
- All families obey [[Think-Like-A-Quant]], [[ADR-002-AI-Is-Not-The-Trader]], [[ADR-003-Deterministic-Trading-Engine]].

### Delivery sequence (knowledge → module)

1. Complete Stat Arb domain + research protocols (this pack)
2. Spec Stat Arb module interfaces on [[Core-Step-Pipeline]]
3. Add vol-targeting / risk-parity as sizing port used by Stat Arb
4. Add momentum and mean-reversion as additional modules sharing the same risk/execution chassis

## References

- [[ADR-004-Strategy-Family-Priority]]
- [[Knowledge-MOC-Strategy-Families]]
- [[Primary-Objective-ATOS-Constitution]]

## Related Notes

- [[Strategy-Family-Statistical-Arbitrage]]
- [[Strategy-Family-Momentum-Trend-Following]]
- [[Strategy-Family-Mean-Reversion]]
- [[Strategy-Family-Risk-Parity-Vol-Targeting]]
- [[Playbook-Promote-Idea-To-Strategy-Module]]
- [[Knowledge-MOC-Quant-Mindset]]
- [[Knowledge-MOC-Home]]

## Implementation Notes

No live capital until Stat Arb module passes promotion gates with costs, cointegration hygiene, and risk limits.

## Future Improvements

- Multi-leg / basket stat arb after pairwise P0 is solid
- Cross-asset CTA book on futures when data adapters exist

## Examples

Operator language: “Deploy the main pairs module” → `strat.statarb.pairs.v1` on Live/Demo runtime.

## AI Summary

P0 Stat Arb pairs module is the priority guest strategy; momentum and mean reversion follow; risk parity is the sizing/allocation layer; ATOS stays a platform.

## Open Questions

- First instrument universe for Stat Arb on MT5 (FX pairs-of-pairs vs equity CFDs vs metals ETFs)—see [[StatArb-Universe-and-Broker-Constraints]]
