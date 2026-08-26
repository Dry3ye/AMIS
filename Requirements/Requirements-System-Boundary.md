---
title: Requirements — System Boundary
purpose: Freeze the ATOS system boundary and tech constraints implied by the Primary Objective and ADRs.
category: Requirements
tags:
  - requirements
  - system-boundary
  - constraints
aliases:
  - System Boundary
created: 2026-08-05
updated: 2026-08-05
status: draft
---

# Requirements — System Boundary

## Purpose

Define what is inside ATOS v1 scope, what is explicitly out of scope, and the constraint stack treated as requirements (not preferences).

## Summary

### In scope (platform)

- Documentation and Obsidian knowledge graph as SSOT
- Deterministic trading domain, risk, execution, analytics, journal, replay, backtesting
- Backend (FastAPI), frontend (React), local AI subsystem (DeepSeek / LM Studio + RAG)
- Broker adapter: MetaTrader 5 first
- Local-first / privacy-first deployment

### Out of scope (non-goals)

- Autonomous LLM trading decisions on the live money path
- Single-purpose trading bots as the product
- Toy examples, placeholders, undocumented features
- Multi-venue institutional DMA megafirm scale in v1 (may be future)

### Constraint stack (frozen)

| Layer | Constraint |
| --- | --- |
| Language / API | Python, FastAPI |
| Frontend | React |
| Broker | MT5 adapter behind hexagonal port |
| Knowledge | Obsidian vault + RAG |
| Local LLM | DeepSeek via LM Studio (swappable) |
| Architecture | SOLID, Clean/Hexagonal, DDD, event-driven where appropriate |
| Invariants | [[ADR-001-Platform-Not-Bot]], [[ADR-002-AI-Is-Not-The-Trader]], [[ADR-003-Deterministic-Trading-Engine]] |

## References

- [[Primary-Objective-ATOS-Constitution]]
- [[ATOS-Constitution]]

## Related Notes

- [[Architecture-ATOS-Overview]]
- [[ADR-001-Platform-Not-Bot]]
- [[ADR-002-AI-Is-Not-The-Trader]]
- [[ADR-003-Deterministic-Trading-Engine]]
- [[Engine-Research-Risk]]
- [[Engine-Research-Execution]]
- [[Engine-Research-Replay-Backtest]]

## Implementation Notes

Any proposal that expands beyond this boundary requires a new ADR.

## Future Improvements

- Functional requirements per engine
- Non-functional: latency budgets (local prop-desk, not HFT microseconds)
- Acceptance criteria checklist per End Goal item

## Examples

**In:** Pre-trade risk gate with hard reject codes between strategy intent and MT5 adapter.

**Out:** Chat prompt that directly calls `order_send` on MT5.

## AI Summary

ATOS v1 boundary = local-first modular platform with FastAPI/React/MT5/Obsidian/DeepSeek; LLM off money path; bots and megafirm DMA out of scope.

## Open Questions

- Paper-trading / demo account mandatory gate before live capital?
- Exact NFRs for order-path latency on local hardware
