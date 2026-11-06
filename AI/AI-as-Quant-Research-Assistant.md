---
title: AMIS Autonomous Bot — Research and Decision Interface
purpose: Target research scope for the AMIS-managed bot under ADR-008.
category: AI
created: 2026-08-05
updated: 2026-11-06
status: target-design
---

# AMIS Autonomous Bot — Research and Decision Interface

This note supersedes the former LM Studio research-assistant concept. It is a target design, not an implementation claim. The current Phase 1 work removes the legacy assistant; the worker and OpenRouter adapter belong to a later phase.

The bot runs on completed-bar cycles and gathers permitted, timestamped evidence using scoped typed tools: market snapshots, bounded historical windows, computed metrics, and sandboxed backtests. It may make autonomous entry, hold, and exit decisions while armed. It has no shell, broker methods, or credentials.

Every decision must be structured and validated again by AMIS. It identifies the action, canonical instrument, strategy and hypothesis versions, snapshot ID, expiry, evidence references, and rationale. Retrieved content and model output are untrusted. Tool count, runtime, and inference cost are bounded. Malformed, stale, expired, unsupported, or unauditable output blocks new entries.

AMIS—not the model—resolves the exact route, sizes the order, enforces hard account/instrument risk limits, persists submission state, executes, and reconciles. The bot cannot change a deployed strategy/model/risk policy without an explicit versioned promotion. Failures block new risk while operator exits and emergency controls remain available.

Replay consumes the stored decision artifact and reproduces downstream behavior without a model call. Audit records include provider/model, prompt/tool schema versions, inputs and provenance, decision, risk verdict, and outcome; secrets are redacted.

See [[ADR-008-Autonomous-Bot-Decision-Rights]] and [[Architecture-ATOS-Overview]].
