---
title: ADR-003 — Deterministic Trading Engine
purpose: Freeze the invariant that trading, risk, and execution core semantics are deterministic, replayable, and testable.
category: Decision Records
tags:
  - adr
  - determinism
  - trading-engine
  - invariant
aliases:
  - ADR-003
  - Deterministic Trading Engine
created: 2026-08-05
updated: 2026-08-05
status: accepted
adr_number: 3
---

# ADR-003 — Deterministic Trading Engine

## Purpose

Freeze determinism as a hard architectural property of ATOS money-path engines (trading domain, risk, execution control).

## Status

**Accepted** — 2026-08-05. Binding for trading, risk, execution, replay, and backtesting designs.

## Context

[[ATOS-Constitution]] requires Deterministic Trading, explainable decisions, testable algorithms, and domain entities with lifecycle, events, history, and audit trails. [[ADR-002-AI-Is-Not-The-Trader]] removes LLMs from decision authority. Replay and backtesting engines ([[Engine-Research-Replay-Backtest]]) are only trustworthy if the same core processes the same event stream identically.

Industry reference architectures (NautilusTrader, TradingChassis, event-driven OMS designs) share a deterministic core with swappable data/execution adapters.

## Decision

1. Given the same ordered **canonical event stream** and **configuration**, the core must produce the same ordered outputs and state ([[Glossary-Deterministic-Trading]]).
2. Money-path core includes at minimum: domain state reduction, strategy evaluation (deterministic modules), [[Engine-Research-Risk|risk admission]], and execution control planning—**before** venue I/O.
3. Venue adapters (e.g. MT5) and simulated exchanges are **outside** the deterministic core boundary; they normalize to/from canonical events.
4. Time on the money path uses an injected clock (wall clock in live; virtual clock in backtest/replay).
5. Risk decisions use stable reason codes; operations are idempotent under replay.
6. Nondeterministic sources (LLM, unordered map iteration affecting decisions, hidden wall-clock branches) are forbidden on the hot path.
7. Backtest and live must share the same core semantics; only data/execution clients differ at the adapter boundary.

## Consequences

### Positive

- Enables unit tests, replay audit, and research-to-live parity
- Supports explainability and journal/analytics integrity
- Aligns with [[Primary-Objective-ATOS-Constitution]] institutional platform goal

### Negative / costs

- More upfront investment in event model, clock, and adapter boundaries
- Some “convenient” async patterns on the hot path are disallowed

### Compliance checks (review gate)

- Is behavior reproducible from recorded events + config?
- Does backtest use the same risk/execution control code as live?
- Any LLM or wall-clock dependency inside core decision code?

## References

- [[ATOS-Constitution]] §PROJECT PHILOSOPHY, §TRADING ENGINE, §AI SYSTEM
- [[Primary-Objective-ATOS-Constitution]]
- [[Engine-Research-Replay-Backtest]]
- [[Engine-Research-Risk]]
- [[Engine-Research-Execution]]
- [NautilusTrader — Why It Exists](https://nautilustrader.io/blog/why-nautilustrader-exists/)
- [TradingChassis Core](https://github.com/TradingChassis/core)
- [HFT Book — Low-Latency Stack](https://hftradingbook.com/systems/low-latency-stack)

## Related Notes

- [[ADR-001-Platform-Not-Bot]]
- [[ADR-002-AI-Is-Not-The-Trader]]
- [[Architecture-ATOS-Overview]]
- [[Glossary-Deterministic-Trading]]
- [[Requirements-System-Boundary]]

## Implementation Notes

- Prefer single-writer / single-threaded processing order for core steps (prop-desk scale; not HFT microsecond mandate, but determinism mandate).
- Persist audit events for every risk admit/reject and order state transition.

## Future Improvements

- ADR for canonical event schema and processing order
- ADR for fill/latency models in simulation

## Examples

**Compliant:** Risk engine function `(state, intent, limits, config) -> Admit|Reject(code)` with pure logic.

**Non-compliant:** Strategy asks LLM “should we buy?” and sends order on “yes.”

## AI Summary

Money-path core is deterministic and shared across live/backtest/replay; adapters alone differ; no LLM or hidden nondeterminism on hot path.

## Open Questions

None — decision accepted. Event schema details deferred to a future ADR.
