---
title: Architecture — ATOS Overview
purpose: Target architecture for the AMIS-managed autonomous trading system.
category: Architecture
tags: [architecture, overview, autonomous-bot, platform]
aliases: [ATOS Architecture Overview]
created: 2026-08-05
updated: 2026-11-06
status: accepted-target
---

# Architecture — ATOS Overview

## Purpose and status

This is the accepted target architecture under [[ADR-008-Autonomous-Bot-Decision-Rights]]. Implementation is phased. Phase 1 establishes durable historical data, typed connectivity boundaries, removes the retired LM Studio assistant, and integrates safe order-submission outcomes. It does not deliver the autonomous worker or authorize live trading.

## Boundaries

- **Operator control plane:** configure allowed instruments, accounts, strategies and hard risk limits; start, pause, disarm and invoke emergency controls. Authentication/authorization is required before controls are exposed beyond loopback.
- **Connectivity:** independent market-data providers, canonical instrument registry, exact route resolution, and broker connectors. Signal feed, paper-fill feed, and execution connector are distinct configuration choices.
- **Autonomous worker:** a separately scheduled and persisted AMIS subsystem, outside the deterministic kernel. It receives completed-bar snapshots and bounded typed research tools; OpenRouter is the first planned model provider. It has no shell, broker credentials, or direct order methods.
- **Deterministic money path:** validates the structured decision, resolves exact instruments/routes, sizes and reserves risk, submits via an adapter, persists attempts and outcomes, and reconciles with broker truth. AMIS hard controls may reject any model decision.
- **Deterministic replay:** consumes recorded decisions and events, never calls the model.
- **Research runtimes:** backtest, replay, and paper execution use the same downstream strategy/risk/execution semantics where applicable. Paper fills are produced by AMIS's simulator against an independent feed, not by the execution broker's demo feed.

```mermaid
flowchart LR
  Operator --> Controls[AMIS operator controls]
  Data[Independent market-data provider] --> Snapshot[Timestamped snapshot and features]
  Snapshot --> Worker[AMIS autonomous worker]
  Research[Typed research tools and sandboxed backtests] <--> Worker
  Model[OpenRouter inference adapter] <--> Worker
  Worker --> Decision[Validated structured decision]
  Decision --> Risk[AMIS deterministic risk and route validation]
  Risk --> Ledger[Durable order and position ledger]
  Ledger --> Sim[AMIS paper simulator]
  Ledger --> Broker[Broker connector]
  Recorded[Recorded decisions and events] --> Replay[Deterministic replay]
  Replay --> Risk
```

## Provider and instrument identity

A canonical instrument is independent of its provider and broker symbols. No implicit symbol or product substitution is permitted. A configured route must match the canonical instrument, account, session, feed freshness, and connector capabilities. A spot/CFD observation may inform another configured product only when explicitly mapped; simulated/executed fills use the actual configured product. Futures require dated-contract identity, expiry, and explicit roll policy.

## Order durability and recovery

Persist the stable client order identity, intent, and risk reservation before submission. Record acknowledgements, fills, partial fills, rejection, cancellation, expiry, and unknown outcomes. Deduplicate broker events and apply position updates idempotently. Disconnects or ambiguous outcomes are unknown, not failures to retry blindly. Reconcile by client order ID, broker ID, and execution history before resuming; if the connector cannot establish truth, block the route for operator resolution. Enforce one active worker per account.

## Release gates

Paper mode precedes broker test-account certification. Live routes require authenticated controls, connector certification, protections, recovery and kill-switch drills, forward-paper evidence, isolated credentials/accounts, and explicit operator sign-off. See [[Planning/AMIS-Production-Roadmap]].

## References

- [[ADR-008-Autonomous-Bot-Decision-Rights]]
- [[ADR-003-Deterministic-Trading-Engine]]
- [[Requirements-System-Boundary]]
- [[ATOS-Constitution]]
