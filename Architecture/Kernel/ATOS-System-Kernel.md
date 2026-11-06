---
title: ATOS System Kernel
purpose: Define the deterministic runtime kernel that hosts trading domain entities, strategy modules, and the core-step pipeline.
category: Architecture
tags:
  - kernel
  - architecture
  - determinism
  - core
aliases:
  - System Kernel
created: 2026-08-05
updated: 2026-08-05
status: active
---

# ATOS System Kernel

## Purpose

Define the deterministic runtime core that hosts trading domain entities, strategy modules, and the [[Core-Step-Pipeline]] — the engine of engines that makes ATOS a platform rather than a bot.

## Summary

The System Kernel is the deterministic heart of ATOS. It provides:

- **Domain entity lifecycle** — every trading concept (symbol, position, intent, hypothesis) has an ID, state, lifecycle, confidence, metadata, events, relationships, history, and audit trail ([[ATOS-Constitution]] §TRADING ENGINE).
- **Core-step pipeline** — the ordered deterministic processing steps from market event to execution decision ([[Core-Step-Pipeline]]).
- **Strategy module hosting** — strategies are replaceable modules loaded into the kernel, never the product itself ([[ADR-001-Platform-Not-Bot]]).
- **Runtime contexts** — Live, Backtest, and Replay runtimes share the same kernel semantics ([[Runtime-Contexts]]).
- **Determinism guarantees** — same ordered event stream + config → same ordered outputs and state ([[ADR-003-Deterministic-Trading-Engine]]).
- **Injected clock and random sources** — wall clock in live; virtual clock in backtest/replay. No hidden nondeterminism on the hot path.

### Kernel boundaries

```mermaid
flowchart LR
  subgraph Kernel [Deterministic Kernel]
    Domain[Trading Domain Entities]
    Pipe[Core-Step Pipeline]
    Strat[Strategy Modules]
    RiskG[Risk Gate]
    ExecP[Execution Planning]
  end

  subgraph Outside [Outside Kernel Boundary]
    Adapter[Independent Data and Broker Connectors]
    Bot[AMIS Bot Worker / Model Provider]
    Gateway[Typed Decision Validation and Ingress]
  end

  Adapter --> Domain
  Pipe --> Domain
  Strat --> Pipe
  Domain --> RiskG
  RiskG --> ExecP
  Bot --> Gateway --> Pipe
  ExecP --> Adapter
```

The kernel never calls an LLM, receives credentials, reads a wall clock directly, or iterates unordered collections in a decision-affecting way. Bot output is treated as untrusted input, converted to a validated, recorded event at the ingress, and processed downstream using deterministic rules. Replay reuses the recorded decision event rather than invoking a model.

## References

- [[ATOS-Constitution]] §TRADING ENGINE, §AI SYSTEM, §PROJECT PHILOSOPHY
- [[Primary-Objective-ATOS-Constitution]]
- [[ADR-001-Platform-Not-Bot]]
- [[ADR-002-AI-Is-Not-The-Trader]]
- [[ADR-003-Deterministic-Trading-Engine]]
- [[Architecture-ATOS-Overview]]

## Related Notes

- [[Core-Step-Pipeline]]
- [[Runtime-Contexts]]
- [[Knowledge-MOC-System-Kernel]]
- [[Think-Like-A-Quant]]
- [[Glossary-Deterministic-Trading]]
- [[Glossary-Intent]]
- [[Engine-Research-Index]]
- [[Knowledge-MOC-Home]]

## Implementation Notes

- Prefer single-writer / single-threaded processing order for core steps (prop-desk scale; determinism mandate, not HFT microseconds).
- Persist audit events for every domain transition and risk admit/reject.
- All kernel public APIs must be documented and unit-testable.

## Future Improvements

- Formal event schema ADR (canonical stream definition)
- Kernel process-state machine documentation
- Hot-path latency budgets (local prop-desk NFRs)

## Examples

**Kernel event flow:** `MarketDataEvent → Domain State Reduction → Strategy Evaluation → Intent → Risk Admission → Execution Plan → Adapter`

**Non-kernel flow (forbidden):** LLM response directly submitted as an order.

## AI Summary

ATOS System Kernel = deterministic, event-driven core hosting domain entities, the core-step pipeline, strategy modules, and risk/execution control — shared identically across Live, Backtest, and Replay runtimes.

## Open Questions

- Exact message bus technology for local-first event delivery (deferred to event-schema research).