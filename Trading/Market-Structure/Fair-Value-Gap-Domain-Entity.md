---
title: Fair Value Gap Domain Entity
purpose: Define the Fair Value Gap (FVG) as a deterministic trading domain entity in the ATOS kernel.
category: Trading
tags:
  - market-structure
  - fvg
  - domain-entity
  - smc
aliases:
  - Fair Value Gap Domain Entity
  - FVG Entity
  - Fair-Value-Gap-Domain-Entity
created: 2026-08-05
updated: 2026-08-05
status: active
---

# Fair Value Gap Domain Entity

## Purpose

Define the Fair Value Gap (FVG) as a deterministic domain entity in the ATOS kernel — a first-class, testable, lifecycle-managed object, not a chart drawing ([[ATOS-Constitution]] §TRADING ENGINE).

## Summary

Per the constitution, trading concepts become domain entities with ID, state, lifecycle, confidence, metadata, events, relationships, history, and audit trail. The FVG is an optional SMC/ICT feature/filter — it does **not** outrank P0–P3 strategy families unless a hypothesis promotes it ([[ADR-004-Strategy-Family-Priority]]).

### FVG definition (deterministic)

A 3-candle imbalance: in an up-impulse, the low of candle 3 is above the high of candle 1, leaving a price gap not traded. Down-impulse mirrors this:

```
Up FVG:  low(c3) > high(c1)  → gap = [high(c1), low(c3)]
Down FVG: high(c3) < low(c1) → gap = [low(c1), high(c3)]
```

### Entity lifecycle

```
detected → active → filled (price re-enters gap) | expired (time/threshold) → archived
```

### Entity attributes

| Field | Type | Notes |
| --- | --- | --- |
| `fvg_id` | string | stable ID, e.g. `fvg.xau.m15.20260805.003` |
| `symbol`, `timeframe` | string | scope |
| `direction` | up / down | impulse direction |
| `gap_high`, `gap_low` | price | invariant bounds |
| `detected_at` | timestamp | from injected clock |
| `state` | enum | active / filled / expired / archived |
| `confidence` | float | optional deterministic score |
| `hypothesis_id` | string | link when used in research |
| `events[]` | list | lifecycle transition audit |

### Determinism

- Detection is a pure function of the candle sequence — no AI, no wall clock, no look-ahead ([[Glossary-Deterministic-Trading]]).
- Expiry rules (e.g., after N bars or % of gap retraced) are config-driven.
- Usable as a filter/feature in a strategy module only after deterministic promotion ([[Playbook-Promote-Idea-To-Strategy-Module]]).

## References

- [[ATOS-Constitution]] §TRADING ENGINE
- [[ADR-004-Strategy-Family-Priority]]
- [[ATOS-System-Kernel]]
- [[Regime-and-Nonstationarity]]

## Related Notes

- [[Priority-Strategy-Families]]
- [[Knowledge-MOC-Strategy-Families]]
- [[Think-Like-A-Quant]]
- [[Hypothesis-First-Research]]
- [[Knowledge-MOC-Quant-Mindset]]
- [[Core-Step-Pipeline]]

## Implementation Notes

- Implement FVG detection as a pure kernel function: `detect(candles) -> list[FVG]`.
- No chart-drawing coupling; entities are data, visualizations are a frontend concern.

## Future Improvements

- Order block (OB) domain entity note.
- Liquidity / swept-liquidity entity definitions.
- FVG-cascade (nested gaps) relationship model.

## Examples

**Compliant:** `detect([c1,c2,c3])` returns `FVG(id, up, high=..., low=..., state=active)`; strategy module may consume it as a filter.

**Non-compliant:** Drawing FVGs on a chart manually and "trading what looks good."

## AI Summary

FVG = deterministic, lifecycle-managed domain entity (detected → active → filled/expired), optional feature/filter, never a priority-ranked strategy without promotion.

## Open Questions

- Whether FVG becomes a persistence entity vs derived-at-runtime (pending database research).