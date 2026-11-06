---
title: ADR-008 — AMIS-Managed Autonomous Trading Bot
purpose: Define decision rights and boundaries for the autonomous AMIS bot and its execution path.
category: Decision Records
tags: [adr, autonomous-bot, ai, execution, risk]
created: 2026-11-06
updated: 2026-11-06
status: accepted
adr_number: 8
---

# ADR-008 — AMIS-Managed Autonomous Trading Bot

## Status

**Accepted** — 2026-11-06. Supersedes [[ADR-002-AI-Is-Not-The-Trader]] and amends [[ADR-001-Platform-Not-Bot]] to allow an autonomous bot as a governed platform subsystem. This authorizes building the bot; it does not certify or authorize live trading.

## Context

AMIS is being developed from a research platform into a broker-independent trading system. The operator starts, pauses, disarms, and emergency-stops an AMIS-managed worker. When armed, the bot may research permitted evidence and issue entry, hold, and exit decisions without per-trade approval. The worker runs outside the deterministic kernel, and its state, configuration, evidence, decisions, and outcomes are persisted by AMIS.

The model is stochastic and external. It therefore cannot own broker credentials, call broker methods, bypass order validation, or redefine the deployed strategy/risk policy during a run. The deterministic core remains responsible for validating decisions, instrument identity, order sizing, limits, execution, reconciliation, and replay of recorded decisions.

## Decision

1. **Autonomous decisions are in scope.** An armed bot may issue structured `ENTER_LONG`, `ENTER_SHORT`, `EXIT`, or `HOLD` decisions on completed-bar cycles without per-trade human approval.
2. **AMIS owns execution authority.** The bot receives scoped research tools and snapshots, not shell access, broker methods, broker credentials, or direct order APIs. AMIS validates the decision and determines the exact instrument, route, size, and order representation.
3. **Hard safety controls are outside model authority.** Instrument/account allowlists, configured risk limits, freshness/session checks, protections, durable order tracking, and operator emergency controls may reject or halt any bot decision. The model cannot raise or disable these controls during a deployment.
4. **No new risk on uncertainty.** Model/data failure, stale or malformed output, unresolved broker submissions, missing mappings, or failed reconciliation blocks new entries. Exits and operator emergency controls must remain available independently of model availability.
5. **The worker is outside the deterministic kernel.** Replay consumes recorded, validated bot decisions and reproduces downstream risk/execution behavior without another model call. Model calls are not made by the core step loop.
6. **Version and audit the whole decision.** Persist snapshot identity, source/freshness, strategy and hypothesis versions, provider/model, prompt/tool schema versions, decision, validation/risk verdict, execution outcome, and redacted errors. Secrets are never written to audit records.
7. **Promotions are explicit.** The bot may run bounded experiments, but a new strategy, model configuration, or risk policy becomes active only through a versioned deployment decision.
8. **Live trading is separately gated.** Paper mode is the first release. A real-money route requires certified connectors, authentication/authorization, tested recovery and emergency procedures, forward-paper evidence, explicit account/instrument/limit approval, and operator sign-off.
9. **OpenRouter is an inference provider, not an authority boundary.** Its server-side key is secret-managed. Provider/model changes are versioned and do not change AMIS's validation, risk, reconciliation, or operator control requirements.

## Consequences

- The product includes an autonomous bot mode; this is not a chat assistant and does not require per-trade approval once safely armed.
- Model quality and availability affect strategy decisions, so cost/time/tool budgets, failure behavior, paper trials, and auditability are release requirements.
- The bot may select decisions but never silently substitute an instrument or route.
- AMIS is not live-ready until later release gates pass. The current MT5 component is read-only and the current execution adapter is a rejection stub.

## References

- [[ADR-002-AI-Is-Not-The-Trader]] (superseded historical decision)
- [[ADR-003-Deterministic-Trading-Engine]]
- [[Architecture-ATOS-Overview]]
- [[Requirements-System-Boundary]]

## Acceptance questions

- Can the model directly call a broker or access a broker secret? **No.**
- Can the armed model make an entry/exit decision without per-trade approval? **Yes.**
- Can model output bypass AMIS validation or hard risk controls? **No.**
- Can replay invoke a live model? **No; replay uses the recorded decision.**
- Does this ADR authorize live money today? **No.**
