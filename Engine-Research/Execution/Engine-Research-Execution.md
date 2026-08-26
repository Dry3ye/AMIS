---
title: Engine Research — Execution
purpose: Deep research synthesis for the ATOS execution engine: order planning, adapter boundary, and fill handling.
category: Research
tags:
  - research
  - engine
  - execution
  - adapters
aliases:
  - Engine-Research-Execution
  - Execution Engine Research
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Engine Research — Execution

## Purpose

Preserve citable, linked research guiding the implementation of the ATOS **execution engine** — the deterministic planner between risk admission and venue adapters.

## Summary

The execution engine converts an **admitted Intent** into a concrete **Order plan**, then submits it through an adapter. It is **inside** the deterministic core up to the adapter boundary; venue behavior (fills, partials, rejections) arrives back as canonical execution events.

```
Admitted Intent → Execution Planning → Order Plan → Adapter (MT5 | Simulated) → Execution Events
```

## Research Findings

### 1. Intent → Order planning

Per [[Glossary-Intent]]: an Intent is *desire*; an Order is *venue-facing artifact*. Planning responsibilities:

- Translate intent's sizing policy into a concrete quantity (respecting venue lot constraints, step sizes).
- Choose order type (market / limit / stop) and price from intent targets + config.
- Generate the order plan with a stable `order_plan_id` and reference the originating `intent_id` and `hypothesis_id`.

### 2. Adapter boundary (hexagonal)

- Broker adapters are **outside** the deterministic core ([[ADR-003-Deterministic-Trading-Engine]]).
- Adapters normalize venue-specific messages to/from **canonical events** (e.g., `OrderSubmitted`, `OrderFilled`, `OrderRejected`).
- P0 adapter: MT5. P1: simulated exchange for backtest/replay parity ([[Runtime-Contexts]]).

### 3. Deterministic requirements

- Order planning is a pure function of (intent, venue config, domain state).
- No wall clock inside planning; time is injected from the runtime context.
- Execution acknowledgements re-enter the pipeline as canonical events so domain state stays consistent.
- Idempotency: order submissions carry a client-supplied ID so replays do not duplicate submits.

### 4. Fill handling

- Live: adapter reports fills as received (market | partial | rejected).
- Simulated: fill model is deterministic given (order plan, market data, config) — no randomness without an injected seeded RNG (and seeded RNGs are permitted only **outside** decision logic, or explicitly configured).
- Fill/latency model realism is a backtest research concern (see [[Engine-Research-Replay-Backtest]]).

### 5. Error handling and recovery

- Define stable error types: `venue.unreachable`, `venue.order_rejected`, `venue.partial_fill`.
- Persist all submission events to the audit trail with `order_plan_id`, `intent_id`, and adapter correlation ID.

## Design Guidance

- Implement an `ExecutionPlanner` interface: `plan(admitted_intent, venue_config) -> OrderPlan`.
- Implement an `ExecutionAdapter` interface: `submit(plan) -> Ack`, `on_events(callback)`.
- Keep planning pure; adapter callbacks deliver canonical events back to the kernel.

## References

- [[ATOS-Constitution]] §TRADING ENGINE
- [[ADR-003-Deterministic-Trading-Engine]]
- [[Core-Step-Pipeline]]
- [[Glossary-Intent]]
- [[Runtime-Contexts]]
- [[Requirements-System-Boundary]] (MT5 constraint)

## Related Notes

- [[Engine-Research-Index]]
- [[Engine-Research-Risk]]
- [[Engine-Research-Replay-Backtest]]
- [[ATOS-System-Kernel]]
- [[Core-Step-Pipeline]]
- [[Glossary-Intent]]
- [[Glossary-Deterministic-Trading]]

## Implementation Notes

- No execution code until Requirements + module documentation meet constitution standards.
- Design the adapter interface before writing the MT5 adapter so the simulated exchange reuses the same contract.
- Persist canonical execution events for the audit trail and replay.

## Future Improvements

- ADR for canonical execution event schema.
- Fill/latency model research note for the simulated exchange.
- Slippage/partial-fill models per asset class.

## Examples

**Compliant:** Intent(side=buy, size_policy=risk_1pct) → planner → OrderPlan(limit, qty=0.10) → MT5 adapter → `OrderFilled` event → domain state updated.

**Non-compliant:** Chat session calls broker `order_send` directly.

## AI Summary

Execution engine = deterministic intent→order planner inside the core; adapters normalize venue traffic to canonical events; fills re-enter the pipeline; MT5 first, simulated exchange for parity.

## Open Questions

- MT5-specific event mapping details — deferred to adapter design.