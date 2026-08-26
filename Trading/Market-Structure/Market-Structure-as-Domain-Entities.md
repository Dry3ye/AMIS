---
title: Market Structure as Domain Entities
purpose: Reframe SMC/ICT chart concepts as testable ATOS domain entities with state and lifecycle—not drawings.
category: Trading
tags:
  - market-structure
  - domain-driven-design
  - smc
aliases:
  - Market Structure Entities
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Market Structure as Domain Entities

## Purpose

Bridge discretionary SMC language and quant/platform requirements: every concept becomes an entity with ID, state, lifecycle, confidence, events, relationships, history, audit ([[ATOS-Constitution]] §TRADING ENGINE).

## Summary

Constitution knowledge categories explicitly include Market Structure, Liquidity, Order Blocks, Fair Value Gaps. ATOS treats them as **detectable objects** in Cache, not pen tools.

| Concept | Entity note |
| --- | --- |
| Order Block | [[Order-Block-Domain-Entity]] |
| Fair Value Gap | [[Fair-Value-Gap-Domain-Entity]] |
| Liquidity pool / sweep | [[Liquidity-Domain-Entity]] |
| BOS / CHoCH | [[Structure-Break-Events]] |

### Detector → Event → Cache

1. Structure detector Actor consumes bars
2. Emits canonical domain events
3. Cache upserts entity state
4. Strategy modules query entities to form intents
5. Journal links trades to entity IDs

### Quant caution

These patterns are **vocabularies for supply/demand and imbalance**, overlapping classical TA. They are hypotheses about persistence—not guaranteed edge ([[Edge-Taxonomy]], [[Overfitting-and-Multiple-Testing]]).

## References

- [[ATOS-Constitution]] knowledge categories
- [[Canonical-Event-Model]]
- [[Think-Like-A-Quant]]

## Related Notes

- [[Order-Block-Domain-Entity]]
- [[Fair-Value-Gap-Domain-Entity]]
- [[Liquidity-Domain-Entity]]
- [[Structure-Break-Events]]
- [[State-Cache-and-Event-Sourcing]]

## Implementation Notes

One detector module per concept family; unit tests on synthetic candle fixtures.

## Future Improvements

- Premium/discount zone entity
- Killzone session entity

## Examples

`fvg_2024-06-01T07:15_XAUUSD_M15_bull` with state `open|partially_filled|filled|invalidated`.

## AI Summary

SMC concepts become stateful domain entities in Cache with events and tests; strategies consume entities, not screenshots.

## Open Questions

- Exact displacement/BOS coupling rules for valid OB (encode in entity note; refine with fixtures)
