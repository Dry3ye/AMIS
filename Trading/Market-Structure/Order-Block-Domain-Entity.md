---
title: Order Block Domain Entity
purpose: Formalize order blocks as ATOS domain entities with detection rules suitable for deterministic engines.
category: Trading
tags:
  - order-block
  - market-structure
  - domain-entity
aliases:
  - Order Block
  - OB Entity
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Order Block Domain Entity

## Purpose

Define Order Block (OB) rigorously enough to detect, store, test, and attach to trade intents.

## Summary

### Informal definition (industry SMC)

Last opposing candle before a strong impulsive move (displacement), often treated as institutional supply/demand footprint. Analytically overlaps classical demand/supply zones.

### Proposed ATOS fields

| Field | Description |
| --- | --- |
| `id` | Stable ID |
| `side` | bullish (demand) / bearish (supply) |
| `instrument_id` | Canonical symbol |
| `timeframe` | Detection TF |
| `zone_high` / `zone_low` | Price bounds |
| `origin_ts` | Formation time |
| `state` | `active` / `mitigated` / `broken` / `expired` |
| `confidence` | Rule-based score 0–1 |
| `linked_fvg_ids` | Related imbalances |
| `linked_bos_event_id` | Structure confirmation |
| `history` / `audit` | Updates |

### Candidate validation filters (hypothesis knobs—not truth)

- Minimum impulse length / ATR multiple
- Requires nearby FVG
- Aligns with higher-timeframe bias
- Proximity to liquidity pool

Each filter is a **parameterized rule** under a hypothesis ID—not folklore.

### Lifecycle events

`OrderBlockCreated`, `OrderBlockTouched`, `OrderBlockMitigated`, `OrderBlockInvalidated`

## References

- [[Market-Structure-as-Domain-Entities]]
- SMC/ICT public explainers (treat as vocabulary, not proof)

## Related Notes

- [[Fair-Value-Gap-Domain-Entity]]
- [[Liquidity-Domain-Entity]]
- [[Structure-Break-Events]]
- [[Hypothesis-First-Research]]
- [[Core-Step-Pipeline]]

## Implementation Notes

Detectors must be pure functions of bar series + config for backtest parity.

## Future Improvements

- Breaker block / mitigation block variants as subtypes

## Examples

Bullish OB: last down candle before 3+ up candles with displacement closing beyond prior swing.

## AI Summary

Order blocks are zoned entities with state machine and optional confluence filters; testable, not mystical.

## Open Questions

- Wick-inclusive vs body-only zone standard for ATOS v1
