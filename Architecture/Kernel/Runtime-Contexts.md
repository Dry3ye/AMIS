---
title: Runtime Contexts
purpose: Define the Live, Backtest, and Replay runtime contexts that share the same deterministic kernel semantics.
category: Architecture
tags:
  - kernel
  - runtime
  - live
  - backtest
  - replay
  - determinism
aliases:
  - Runtime Contexts
created: 2026-08-05
updated: 2026-08-05
status: active
---

# Runtime Contexts

## Purpose

Define how the three ATOS runtime modes — **Live**, **Backtest**, and **Replay** — share the identical deterministic kernel while differing only at the adapter and clock boundaries.

## Summary

[[ADR-003-Deterministic-Trading-Engine]] requires that Backtest and Live share the same core semantics. The mechanism for this is a runtime context: a thin configuration of the kernel's **clock source**, **data source**, and **execution sink**, with no changes to domain, strategy, risk, or execution-planning logic.

### The three contexts

| Aspect | Live | Backtest | Replay |
| --- | --- | --- | --- |
| Clock | Wall clock (injected) | Virtual clock driven by historical events | Virtual clock driven by recorded events |
| Data | Adapter (MT5 tick/bar stream) | Historical dataset from data store | Pre-recorded event stream from audit log |
| Execution | MT5 adapter (real/demo) | Simulated exchange (fill model) | Simulated exchange (recorded fills or re-simulation) |
| Purpose | Production trading | Research on historical data | Auditing / reproducing past behavior |
| Config | Live account config | Backtest config (costs, dates, symbols) | Replay config (range, event subset) |

### What is identical across contexts

- Domain entity lifecycle code
- Core-step pipeline step order
- Strategy module code
- Risk gate logic
- Execution planning logic

### What differs per context

- Clock implementation (wall vs virtual)
- Data adapter (MT5 live vs historical loader vs event log reader)
- Execution adapter (MT5 vs simulated exchange fill model)

### Parity guarantee

Given the same ordered canonical event stream and configuration, all three contexts must produce identical kernel-internal decisions. Differences appear **only** after the execution boundary (e.g., live fills vs simulated fills).

## References

- [[ADR-003-Deterministic-Trading-Engine]]
- [[ATOS-System-Kernel]]
- [[Core-Step-Pipeline]]
- [[Architecture-ATOS-Overview]]
- [[Engine-Research-Replay-Backtest]]

## Related Notes

- [[ATOS-System-Kernel]]
- [[Core-Step-Pipeline]]
- [[Engine-Research-Execution]]
- [[Engine-Research-Risk]]
- [[Glossary-Deterministic-Trading]]
- [[Knowledge-MOC-System-Kernel]]

## Implementation Notes

- Implement runtime context as a composition root: inject clock, data adapter, execution adapter into the same kernel assembly.
- Backtest and Replay must use the same simulated exchange code path for post-kernel behavior.

## Future Improvements

- Fill/latency model ADR for the simulated exchange (realistic partial fills, slippage).
- UI/CLI selection surface for choosing runtime context in backend and frontend.

## Examples

**Live:** wall clock + MT5 socket + real account.
**Backtest:** virtual clock over 2019–2025 XAUUSD M15 bars + simulated fills with cost model.
**Replay:** record today's event stream, replay it tomorrow with identical kernel outputs (audit/proof).

## AI Summary

Live/Backtest/Replay = same deterministic kernel, different clock/data/execution adapters; parity is guaranteed by construction.

## Open Questions

- Granularity of virtual clock steps in backtest (bar-close vs tick) — pending event-schema research.