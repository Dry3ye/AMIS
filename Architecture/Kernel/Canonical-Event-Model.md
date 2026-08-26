---
title: Canonical Event Model
purpose: Define the normalized event vocabulary that all ATOS runtimes and adapters must speak.
category: Architecture
tags:
  - events
  - domain-model
  - kernel
aliases:
  - Canonical Events
  - Event Model
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Canonical Event Model

## Purpose

Specify that raw MT5 ticks, CSV bars, and sim fills all become **canonical events** before the [[ATOS-System-Kernel]] core step—so quant logic never depends on broker quirks.

## Summary

A canonical event is a typed, versioned, timestamped fact:

| Field | Meaning |
| --- | --- |
| `event_id` | Stable unique ID |
| `event_type` | Enum (Bar, Trade, Quote, Timer, OrderAck, Fill, …) |
| `ts_event` | Domain time (when it happened in the market/domain) |
| `ts_init` | System time (when ATOS ingested/created the object) |
| `instrument_id` | Canonical symbol (not broker-raw) |
| `payload` | Strongly typed body |
| `source` | `live` / `historical` / `sim` / `replay` |
| `schema_version` | For forward compatibility |

### Dual timestamps

Domain time drives strategy causality. System time supports ops and latency metrics. Mixing them on the decision path causes look-ahead and nondeterminism bugs.

### Event families

1. **Market data** — bars, trades, quotes, book snapshots
2. **Time** — timers, session open/close, killzone windows (as time events, not magic)
3. **Order / execution** — ack, reject, fill, cancel
4. **Risk** — admit, reject, kill engaged
5. **Domain structure** (quant concepts as events) — structure break detected, liquidity sweep tagged, FVG opened/filled—see [[Market-Structure-as-Domain-Entities]]
6. **System** — component started/stopped, reconcile diff

## Quant implication

Thinking like a quant means reasoning over **streams of facts**, not screenshots. If a concept cannot become an event or entity with state, it cannot be tested ([[Think-Like-A-Quant]]).

## References

- [[ATOS-System-Kernel]]
- [[Engine-Research-Replay-Backtest]]
- [[ADR-003-Deterministic-Trading-Engine]]
- [NautilusTrader event sourcing](https://nautilustrader.io/docs/latest/concepts/event_sourcing/)

## Related Notes

- [[Event-Loop-and-Message-Bus]]
- [[Core-Step-Pipeline]]
- [[Clock-and-Time-Model]]
- [[Order-Block-Domain-Entity]]
- [[Fair-Value-Gap-Domain-Entity]]

## Implementation Notes

Adapters own translation **to** canonical form. Core and strategies never parse MT5-specific structs.

## Future Improvements

- Full JSON Schema / Protobuf catalog in `API/` folder
- Event taxonomy ADR

## Examples

MT5 `OnTick` → adapter emits `QuoteTick` canonical events with `instrument_id=XAUUSD`, `ts_event` from tick time.

## AI Summary

All inputs become typed dual-timestamped canonical events; domain concepts must be eventable to be quant-testable.

## Open Questions

- Bar aggregation inside Data path vs pre-aggregated only for v1
- Whether domain structure detectors are Actors or Strategy helpers
