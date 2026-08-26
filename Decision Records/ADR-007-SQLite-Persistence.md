---
title: "ADR-007: SQLite as Local-First Persistence"
status: accepted
date: 2026-08-06
related: [ADR-006, Requirements-System-Boundary]
---

# ADR-007: SQLite as Local-First Persistence

## Context

The system boundary is local-first / privacy-first ([[Requirements-System-Boundary]]). The kernel must persist ordered events, domain state, run tracking, and metadata durably without a server dependency. Postgres/MySQL add operational weight against the local-first constraint.

## Decision

Use SQLite as the single embedded persistence store for ATOS v1:

- **Event log** — append-only canonical events ([[ADR-006-Canonical-Event-Schema]]) stored as JSON in one table, indexed by aggregate_id, event_type, and occurred_at.
- **Metadata / manifests** — download manifests, data acceptance records, run tracking.
- **Config** — local config keys either in SQLite or TOML files (TOML for hand-editable).
- Schema managed by explicit versioned migration scripts under `backend/atos/db/migrations/`; a `schema_version` table tracks the applied version.
- WAL mode for read/write concurrency; foreign keys ON.

## Consequences

- Zero-ops durability and backup (single file under `data/atos.db`).
- Deterministic replay reads straight from the event log.
- Migration discipline: every schema change = new numbered migration.
- Not suitable for multi-instance HFT-scale writes (out of scope per boundary).

## Status

Accepted. Implemented in `backend/atos/db/`.