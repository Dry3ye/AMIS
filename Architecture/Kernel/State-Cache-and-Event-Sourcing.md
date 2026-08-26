---
title: State Cache and Event Sourcing
purpose: Document ATOS in-memory cache and append-only event history for state, audit, and replay.
category: Architecture
tags:
  - cache
  - event-sourcing
  - audit
aliases:
  - Cache
  - Event Store
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# State Cache and Event Sourcing

## Purpose

Explain where “the truth” lives during a run (cache) and across time (event store)—required for quant post-mortems and deterministic replay.

## Summary

### Cache (hot)

In-memory projections:

- Instruments, latest bars/quotes
- Orders, positions, accounts
- Risk reservations and limits snapshot
- Domain entities: active [[Order-Block-Domain-Entity|order blocks]], [[Fair-Value-Gap-Domain-Entity|FVGs]], liquidity pools, structure state

Strategies read Cache; they do not own parallel secret state that cannot be rebuilt from events.

### Event store (cold / durable)

Append-only log of state-affecting messages. Enables:

- [[Runtime-Contexts|Replay]]
- Audit trails / Decision Records linkage
- Divergence tests (live vs shadow replay)

### Rebuild rule

`Cache_at_T = fold(events_0..T, initial_config)`

If you cannot rebuild it, you cannot trust it.

## References

- [[Engine-Research-Replay-Backtest]]
- [[Canonical-Event-Model]]
- [NautilusTrader Event Sourcing](https://nautilustrader.io/docs/latest/concepts/event_sourcing/)

## Related Notes

- [[ATOS-System-Kernel]]
- [[Core-Step-Pipeline]]
- [[Market-Structure-as-Domain-Entities]]
- [[ADR-003-Deterministic-Trading-Engine]]

## Implementation Notes

Local-first: start with file/SQLite event log; optimize later. Every risk decision and fill must be stored.

## Future Improvements

- Snapshots for fast replay warmup
- Checksums in run manifests

## Examples

Replay last Friday’s session → identical risk rejects and position path → journal explanation matches.

## AI Summary

Cache is the live projection; event store is the durable truth; fold events to rebuild; enables quant audit and parity.

## Open Questions

- Snapshot cadence vs full replay cost on local hardware
