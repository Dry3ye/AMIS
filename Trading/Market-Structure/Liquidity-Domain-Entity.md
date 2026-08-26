---
title: Liquidity Domain Entity
purpose: Formalize liquidity pools and sweeps as ATOS entities for structure-based strategies.
category: Trading
tags:
  - liquidity
  - sweep
  - market-structure
aliases:
  - Liquidity Pool
  - Liquidity Sweep
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Liquidity Domain Entity

## Purpose

Represent stop clusters / equal highs-lows and sweep events so strategies can condition on liquidity engineering narratives in a testable way.

## Summary

### Pool entity

| Field | Meaning |
| --- | --- |
| `id` | Stable ID |
| `kind` | `equal_highs` / `equal_lows` / `swing_high` / `swing_low` / `session_high` … |
| `price` / `band` | Level or thin zone |
| `side` | buy-side stops below / sell-side above (convention documented) |
| `state` | `resting` / `swept` / `stale` |
| `strength` | Touches / confluence score |

### Sweep event

Price trades beyond pool then closes back (rules parameterized). Links to subsequent OB/FVG entries in many SMC playbooks—again, **hypothesis**, not axiom.

### Quant framing

Liquidity sweeps are claims about **order clustering and stop runs**. Edge may be behavioral/flow ([[Edge-Taxonomy]]). Require OOS proof.

## References

- [[Market-Structure-as-Domain-Entities]]
- [[Structure-Break-Events]]

## Related Notes

- [[Order-Block-Domain-Entity]]
- [[Fair-Value-Gap-Domain-Entity]]
- [[Hypothesis-First-Research]]

## Implementation Notes

Swing detection algorithm must be deterministic (same pivots in backtest/live).

## Future Improvements

- Volume/tick proxy for pool strength when available

## Examples

Two equal lows within N pips → `equal_lows` pool; wick beyond + reclaim → `LiquiditySwept` event.

## AI Summary

Liquidity pools and sweeps are stateful entities/events; useful vocabulary if tested; not automatic alpha.

## Open Questions

- Pivot lookback standard per timeframe
