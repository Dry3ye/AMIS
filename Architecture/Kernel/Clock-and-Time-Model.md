---
title: Clock and Time Model
purpose: Define how ATOS handles time so backtests, sessions, and live trading share causal semantics.
category: Architecture
tags:
  - clock
  - time
  - determinism
aliases:
  - Time Model
  - Virtual Clock
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Clock and Time Model

## Purpose

Prevent the classic quant failure mode: strategies that secretly depend on wall-clock `now()` and then diverge in backtest vs live.

## Summary

The [[ATOS-System-Kernel]] injects a **Clock** port:

| Runtime | Clock behavior |
| --- | --- |
| Live | Advances with wall time; timers schedule real delays |
| Backtest | Virtual clock jumps to next event timestamp |
| Replay | Virtual clock follows recorded `ts_event` stream |

### Rules

1. Money-path code asks `clock.utc_now()` / `clock.timestamp()`—never OS time directly
2. Session filters (London/NY killzones) are functions of clock + calendar config
3. Timers emit time events onto the [[Event-Loop-and-Message-Bus|bus]]
4. Time never goes backwards; violations halt the run

### Why quants care

Edges often are **time-conditioned** (session liquidity, news windows). Encoding time as first-class events makes those hypotheses testable and journalable ([[Think-Like-A-Quant]]).

## References

- [[Runtime-Contexts]]
- [[ADR-003-Deterministic-Trading-Engine]]
- [[Engine-Research-Replay-Backtest]]

## Related Notes

- [[ATOS-System-Kernel]]
- [[Canonical-Event-Model]]
- [[Playbook-Quant-Daily-Research]]

## Implementation Notes

Calendar/timezone config versioned; FX/metal sessions documented per instrument.

## Future Improvements

- Trading calendar entity per instrument
- News blackout schedule as time policy

## Examples

Backtest at 2024-03-15 07:00 UTC London open fires the same session filter as live at that domain time.

## AI Summary

Injected clock (wall or virtual) is mandatory; session logic is eventable; no raw OS time on money path.

## Open Questions

- Nanosecond vs millisecond resolution for ATOS v1 (prop-desk: ms may suffice)
