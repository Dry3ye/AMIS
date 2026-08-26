---
title: "ADR-006: Canonical Event Schema"
status: accepted
date: 2026-08-06
related: [ADR-003, ATOS-System-Kernel, Core-Step-Pipeline]
---

# ADR-006: Canonical Event Schema

## Context

The kernel is event-driven ([[ATOS-System-Kernel]]). Live, Backtest, and Replay runtimes must process the identical ordered event stream ([[ADR-003-Deterministic-Trading-Engine]]). Without a canonical schema, adapter-specific payloads leak into the kernel and determinism breaks.

## Decision

Adopt a typed, versioned canonical event model:

- Every domain event has: `event_id` (uuid4), `event_type`, `occurred_at`, `aggregate_id`, `version`, immutable `payload`.
- Events are pydantic models — validated, self-describing, serializable to JSON for storage in [[ADR-007-SQLite]].
- Adapters translate external data into canonical events at the boundary; the kernel never consumes raw external formats.
- Event types are namespaced: `market.data`, `intent.created`, `intent.admitted`, `intent.rejected`, `hypothesis.created`.
- Events are appended, never mutated.

## Consequences

- Deterministic replay: same event stream → same state.
- Adapter changes don't ripple into the kernel.
- New event types require schema review (extension, not mutation).

## Status

Accepted. Implemented in `backend/atos/events/`.