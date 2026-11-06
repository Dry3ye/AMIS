---
title: Event Loop and Message Bus
purpose: Document how ATOS routes events through a deterministic loop so engines stay decoupled and reproducible.
category: Architecture
tags:
  - kernel
  - message-bus
  - event-loop
aliases:
  - Message Bus
  - Event Loop
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Event Loop and Message Bus

## Purpose

Define the nervous system of the [[ATOS-System-Kernel]]: a single ordered event loop and topic-based message bus that decouples data, strategies, risk, execution, analytics, and journaling.

## Summary

ATOS is **event-driven**. Nothing “polls the world” inside the core. The runtime pushes [[Canonical-Event-Model|canonical events]] onto the bus; handlers run **synchronously in deterministic order** on the core thread. Side effects that need I/O happen at adapter boundaries after the core step completes.

### Why a bus (not direct calls)

- Attach audit, metrics, and bot-evidence consumers outside the deterministic handler path
- Same events in backtest and live → parity
- Clear publish/subscribe boundaries for hexagonal architecture

### Ordering rules (v1 intent)

1. Time events (timers) and market events ordered by domain timestamp
2. Deterministic tie-break (e.g. event type priority, then deterministic ID)
3. No concurrent handler execution on the money path
4. Handlers must not block on network I/O

## Topic sketch (illustrative)

| Topic pattern | Producers | Consumers |
| --- | --- | --- |
| `data.bar.*` | Data client | Strategies, indicators |
| `data.trade.*` | Data client | Strategies |
| `order.*` | Execution engine | Strategies, journal, analytics |
| `risk.decision.*` | Risk engine | Audit, UI |
| `system.lifecycle.*` | Kernel | All components |

## References

- [[ATOS-System-Kernel]]
- [[Canonical-Event-Model]]
- [[Core-Step-Pipeline]]
- [NautilusTrader messaging concepts](https://deepwiki.com/nautechsystems/nautilus_trader/2-core-architecture)

## Related Notes

- [[Clock-and-Time-Model]]
- [[Runtime-Contexts]]
- [[State-Cache-and-Event-Sourcing]]
- [[Knowledge-MOC-System-Kernel]]
- [[ADR-003-Deterministic-Trading-Engine]]

## Implementation Notes

MessageBus calls from the core thread only. Cold-path logging may enqueue to a separate worker **after** the step result is sealed.

## Future Improvements

- Priority classes for kill-switch vs normal market data
- Backpressure policy when live feed floods the bus

## Examples

Bar close event → indicator actors update → strategy `on_bar` → intent → risk topic → execution command topic.

## AI Summary

Single-threaded deterministic event loop + topic bus decouples ATOS engines and preserves live/backtest parity.

## Open Questions

- Exact priority table for simultaneous events
- Whether request/reply patterns are allowed on core thread (prefer events-only for money path)
