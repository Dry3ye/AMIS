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
updated: 2026-11-06
status: accepted-target
---

# Requirements — System Boundary

## Purpose

Define the accepted target scope for AMIS's phased autonomous-trading platform and the safety constraints treated as requirements.

## Summary

### In scope (target platform)

- AMIS-managed autonomous bot with operator start, pause, disarm, and emergency controls
- Broker-independent market-data and execution connectivity, canonical instrument identity, and exact route resolution
- Deterministic risk, order validation, durable execution/reconciliation, analytics, journal, replay, backtesting, and AMIS-managed paper fills
- Backend (FastAPI), frontend (React), server-side model provider adapter (OpenRouter first), and deterministic fake model for tests
- Phased certification from historical data and paper trading through broker test accounts; live is a separate gated release

### Out of scope for the first release

- Direct model access to shell, broker APIs, credentials, or unbounded system tools
- Model-controlled changes to deployed strategy or hard risk policy during a run
- Futures trading before contract, venue, session, expiry and roll support is certified
- Live-money activation before authenticated controls, connector certification, recovery drills, forward-paper evidence, and operator sign-off

### Constraint stack

| Layer | Constraint |
| --- | --- |
| Language / API | Python, FastAPI |
| Frontend | React |
| Connectivity | Provider and broker SDKs remain at typed hexagonal edges |
| Model | OpenRouter first; deterministic fake provider in tests; server-side secret only |
| Architecture | Worker outside deterministic kernel; AMIS validates and executes all decisions |
| Safety | Hard risk, exact instrument mapping, durable reconciliation, operator controls |
| Invariants | [[ADR-001-Platform-Not-Bot]], [[ADR-003-Deterministic-Trading-Engine]], [[ADR-008-Autonomous-Bot-Decision-Rights]] |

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

AMIS target boundary = broker-independent platform with an AMIS-managed autonomous bot; model decisions are bounded and validated by AMIS, and live execution remains a gated milestone.

## Open Questions

- Paper-trading / demo account mandatory gate before live capital?
- Exact NFRs for order-path latency on local hardware
