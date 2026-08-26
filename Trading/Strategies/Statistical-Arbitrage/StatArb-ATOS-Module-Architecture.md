---
title: Stat Arb ATOS Module Architecture
purpose: Map statistical arbitrage onto ATOS kernel, intents, risk, and runtimes as the P0 strategy module.
category: Architecture
tags:
  - module
  - statistical-arbitrage
  - architecture
aliases:
  - StatArb Module
  - StatArb-ATOS-Module-Architecture
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Stat Arb ATOS Module Architecture

## Purpose

Specify how the “main pairs bot” is actually a **strategy module** on the [[ATOS-System-Kernel]], preserving platform invariants.

## Summary

### Package

`strat.statarb.pairs.v1` (name illustrative)

### Components

| Component | Responsibility |
| --- | --- |
| PairBookLoader | Loads versioned tradeable pairs (offline discovery output) |
| SpreadEngine | Maintains residual, γ, z, half-life in Cache |
| CointegrationWatchdog | Scheduled re-tests; emits break events |
| SignalPolicy | Z-score rules → candidate paired intents |
| PairIntentFactory | Builds linked dual-leg intents + metadata |
| (Shared) Risk | Admits/rejects gross/net/pair caps |
| (Shared) Execution | Parent/child pair orders |
| (Shared) Journal | Notes per trade with pair_id + hypothesis_id |

### Event flow

```mermaid
flowchart LR
  MD[Market Data] --> SE[SpreadEngine]
  SE --> SIG[SignalPolicy]
  SIG --> INT[Paired Intents]
  INT --> RISK[Risk Engine]
  RISK --> EX[Execution Control]
  EX --> AD[Adapters]
  WD[Cointegration Watchdog] --> SE
```

### Determinism

Discovery batch may be offline; **online module** only reads PairBook + market events. No LLM in signal path ([[ADR-002-AI-Is-Not-The-Trader]]).

### Runtimes

Identical module in Backtest/Replay/Live ([[Runtime-Contexts]]). Sim must model dual-leg fills and costs.

## References

- [[Strategy-Family-Statistical-Arbitrage]]
- [[Core-Step-Pipeline]]
- [[ADR-004-Strategy-Family-Priority]]
- [[ADR-001-Platform-Not-Bot]]

## Related Notes

- [[StatArb-Risk-Execution-Costs]]
- [[Spread-Construction-and-Hedge-Ratio]]
- [[Playbook-Promote-Idea-To-Strategy-Module]]
- [[Glossary-Intent]]
- [[Glossary-Hypothesis-ID]]

## Implementation Notes

Documentation pack for module must meet constitution Documentation Standards before coding.

## Future Improvements

- Multi-pair portfolio optimizer (gross/net) as separate service

## Examples

Intent metadata: `{pair_id, hypothesis_id, z, gamma, leg:[A,B], action:enter_long_spread}`.

## AI Summary

Stat Arb is a kernel strategy module with spread engine, watchdog, paired intents, shared risk/execution—not a standalone EA bot.

## Open Questions

- In-process vs separate research service for Johansen batch jobs
