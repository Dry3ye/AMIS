---
title: Core Step Pipeline
purpose: Define the ordered deterministic processing pipeline from market event to execution decision.
category: Architecture
tags:
  - kernel
  - pipeline
  - determinism
  - core
aliases:
  - Core-Step-Pipeline
created: 2026-08-05
updated: 2026-08-05
status: active
---

# Core Step Pipeline

## Purpose

Define the canonical ordered processing steps the ATOS kernel applies to every market event — the deterministic spine shared by Live, Backtest, and Replay runtimes.

## Summary

The Core Step Pipeline is the fixed sequence of deterministic steps that transforms raw market data into execution decisions. It is the literal implementation of [[ADR-003-Deterministic-Trading-Engine]]: given the same ordered event stream and configuration, the pipeline produces the same ordered outputs and state.

### Canonical steps

```
1. MarketDataEvent (normalized by adapter)
   ↓
2. Domain State Reduction      — update entity state (symbol, position, etc.)
   ↓
3. Strategy Evaluation         — run loaded strategy modules (deterministic)
   ↓
4. Intent Creation             — strategy emits Intent with hypothesis_id + rationale
   ↓
5. Risk Admission              — deterministic risk gate: Admit | Reject(reason_code)
   ↓
6. Execution Planning          — order plan (limit/stop/market, sizing from intent policy)
   ↓
7. Execution Event             — sent to adapter (MT5 or Simulated Exchange)
```

### Pipeline invariants

- **Single ordered stream** — events are processed in canonical order; no unordered collection iteration affects decisions.
- **Injected clock** — wall clock in Live; virtual clock in Backtest/Replay (governed by [[Runtime-Contexts]]).
- **No LLM on the hot path** — AI lives on the research/documentation plane only ([[ADR-002-AI-Is-Not-The-Trader]]).
- **Idempotent replay** — replaying the same stream + config reproduces identical state and outputs.
- **Audit events** — every admit/reject and order transition is persisted for the audit trail.

### Intent vs Order

Per [[Glossary-Intent]]: an **Intent** is the strategy module's desired trade action *before* risk and execution planning. An **Order** is the venue-facing artifact *after* risk admission and execution control.

## References

- [[ADR-003-Deterministic-Trading-Engine]]
- [[ATOS-System-Kernel]]
- [[Glossary-Intent]]
- [[Architecture-ATOS-Overview]]
- [[ATOS-Constitution]] §TRADING ENGINE

## Related Notes

- [[ATOS-System-Kernel]]
- [[Runtime-Contexts]]
- [[Engine-Research-Execution]]
- [[Engine-Research-Risk]]
- [[Glossary-Deterministic-Trading]]
- [[Glossary-Hypothesis-ID]]
- [[Knowledge-MOC-System-Kernel]]

## Implementation Notes

- Implement as a single-writer processor; strategy modules are pure functions of (state, event) → list of Intents.
- Risk gate must be a pure function: `(state, intent, limits, config) → Admit | Reject(reason_code)`.
- Execution planning converts admitted Intents into concrete Order plans using the intent's sizing policy and venue constraints.

## Future Improvements

- ADR for canonical event schema defining every event type's fields and ordering rules.
- Golden fixtures: recorded streams of (events, config, expected outputs) for regression tests.

## Examples

**Compliant flow:** Market tick → domain state updated → StatArb pairs module emits Intent → risk gate admits → execution plan creates venue order → MT5 adapter sends.

**Non-compliant flow:** SKIP → strategy asks LLM "should we buy?" → order sent on "yes".

## AI Summary

Core Step Pipeline = fixed deterministic sequence (data → domain → strategy → intent → risk → execution) shared by all runtimes; AI never joins the hot path.

## Open Questions

- Whether execution acknowledgements from adapters re-enter the pipeline as canonical events (pending event-schema ADR).