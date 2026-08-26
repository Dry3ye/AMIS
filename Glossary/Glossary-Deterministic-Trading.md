---
title: Glossary — Deterministic Trading
purpose: Define deterministic trading as required by ATOS constitution and ADR-003.
category: Glossary
tags:
  - glossary
  - determinism
  - trading-engine
aliases:
  - Deterministic Trading
created: 2026-08-05
updated: 2026-08-05
status: active
---

# Glossary — Deterministic Trading

## Purpose

Canonical definition of deterministic trading for ATOS money-path engines.

## Summary

**Deterministic trading** means: given the same ordered event stream and configuration, the trading/risk/execution core produces the same ordered outputs and state transitions. Behavior must not depend on LLM sampling, wall-clock races, or nondeterministic iteration on the hot path. Enables unit tests, replay, audit, and backtest↔live parity.

## References

- [[ADR-003-Deterministic-Trading-Engine]]
- [[Primary-Objective-ATOS-Constitution]]
- [[Engine-Research-Replay-Backtest]]

## Related Notes

- [[Glossary-Trading-Operating-System]]
- [[ADR-002-AI-Is-Not-The-Trader]]
- [[Architecture-ATOS-Overview]]

## Implementation Notes

Clock and random sources on the money path must be injected (virtual clock in backtest/replay).

## Future Improvements

- Formal event ordering rules ADR

## Examples

Same bar/tick sequence + config → identical risk admits/rejects and order intents across runs.

## AI Summary

Same inputs + config → same trading decisions; required for replay, tests, and parity.

## Open Questions

None.
