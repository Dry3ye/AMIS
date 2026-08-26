---
title: Engine Research — Replay & Backtest
purpose: Deep research synthesis for ATOS replay and backtesting: parity, event storage, fill modeling, and evaluation discipline.
category: Research
tags:
  - research
  - engine
  - replay
  - backtest
  - determinism
aliases:
  - Engine-Research-Replay-Backtest
  - Replay Backtest Research
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Engine Research — Replay & Backtest

## Purpose

Preserve citable, linked research guiding implementation of the ATOS **replay and backtesting engines** — the runtime contexts that validate research against history and prove live behavior ([[Runtime-Contexts]]).

## Summary

Backtest and Replay are **runtime contexts** over the same deterministic kernel. They differ only in data source, clock, and execution sink. This is the literal guarantee of research→live parity in [[ADR-003-Deterministic-Trading-Engine]].

```
Kernel (shared) ← Live    : wall clock, MT5 adapter
Kernel (shared) ← Backtest: virtual clock, historical data, simulated exchange
Kernel (shared) ← Replay  : virtual clock, recorded event log, simulated exchange
```

## Research Findings

### 1. Parity by construction

- Same canonical event schema and config → identical kernel decisions in all three runtimes.
- Differences appear only after the execution boundary (live venue vs simulated fill model).
- **Parity test:** replay a recorded live event stream; kernel outputs must match the recorded decisions exactly.

### 2. Event storage

- Persist a canonical **event log**: every market data event, domain transition, intent, risk decision, and execution event.
- The event log is the replay source of truth and the audit trail.
- Storage must support range queries (by time, event type, hypothesis_id, run_id).

### 3. Data requirements

- Backtest data: historical bars/ticks with timestamps, normalized to canonical events.
- Represent data gaps honestly (no look-ahead bias, no forward-filled invention).
- Versioned datasets with checksums so backtests are reproducible.

### 4. Fill modeling

- Simulated exchange determines fills from (order plan, market data, config).
- P0: conservative immediate-or-cancel with spread + slippage + commission from the cost model ([[Cost-Aware-Evaluation]]).
- Complexity layered later: partial fills, latency, queue position — each behind config.

### 5. Evaluation discipline

- Backtest is **evidence**, not truth. Apply [[Evidence-Boundary]], [[Walk-Forward-and-OOS]], and [[Overfitting-and-Multiple-Testing]].
- Every run records: run_id, hypothesis_id, config hash, dataset hash, metrics ([[Expectancy-Sharpe-and-Metrics]]), cost model version.

## Design Guidance

- Implement `BacktestRuntime` and `ReplayRuntime` as thin composition roots over the same kernel assembly.
- Canonical event log format shared between backtest output and live audit.
- Provide a metrics computation service keyed by run_id / hypothesis_id.

## References

- [[ATOS-Constitution]] §TRADING ENGINE, §PROJECT PHILOSOPHY
- [[ADR-003-Deterministic-Trading-Engine]]
- [[Runtime-Contexts]]
- [[Core-Step-Pipeline]]
- [[Expectancy-Sharpe-and-Metrics]]

## Related Notes

- [[Engine-Research-Index]]
- [[Engine-Research-Risk]]
- [[Engine-Research-Execution]]
- [[ATOS-System-Kernel]]
- [[Runtime-Contexts]]
- [[Walk-Forward-and-OOS]]
- [[Cost-Aware-Evaluation]]
- [[Overfitting-and-Multiple-Testing]]

## Implementation Notes

- No backtest/replay code until Requirements + module documentation meet constitution standards.
- Design the simulated exchange contract to match the MT5 adapter contract (same canonical events).
- Ship golden fixtures before the engine: recorded streams with expected outputs.

## Future Improvements

- ADR for canonical event log format and storage engine.
- Fill/latency model research for realistic simulation.
- Dataset versioning and integrity research.

## Examples

**Parity check:** Run live for a day → export event log → replay it tonight → decisions match exactly.

**Backtest discipline:** 2019–2024 in-sample dev → 2025 sealed OOS → promote only if net-of-cost edge holds ([[Walk-Forward-and-OOS]]).

## AI Summary

Replay/Backtest = same deterministic kernel with virtual clock, historical/recorded data, simulated exchange; event log is source of truth; evaluation discipline prevents overfitting mirages.

## Open Questions

- Storage engine for event log (embedded DB vs file-based) — pending database schema research.