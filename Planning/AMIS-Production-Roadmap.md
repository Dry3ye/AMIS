---
title: AMIS Production Roadmap
purpose: Phase-gated implementation and acceptance evidence for the autonomous broker-independent trading system.
category: Planning
tags: [planning, roadmap, production, autonomous-bot]
created: 2026-11-06
updated: 2026-11-06
status: active
---

# AMIS Production Roadmap

This roadmap supersedes the legacy beta plan where they conflict. Work is delivered one phase at a time against [[ADR-008-Autonomous-Bot-Decision-Rights]]. No phase implies live-trading approval.

| Phase | Deliverable | Acceptance evidence | Status |
|---|---|---|---|
| 1 | Platform foundation: supersede assistant policy, remove LM Studio assistant, integrate submission-outcome branch, define typed connectivity, import historical CSV bars into backtests | Existing DB opens without loss; no LM Studio setup; imported source/symbol/checksum provenance survives; deterministic synthetic and replay tests pass; tests cover pre-submit attempt, ack/reject, uncertain halt | In progress |
| 2 | Autonomous paper bot: AMIS worker, OpenRouter, independent feed, AMIS simulator, dashboard controls, decision/audit records | Fake-model end-to-end entry/exit; one decision per completed bar; model/data/budget/stale/malformed failures block entries; live-model smoke in paper mode | Not started |
| 3 | Durable execution and first broker certification (MT5) | Crash/restart reconciliation; no duplicate submits; rejection, partial-fill, event-order, cancel-race, disconnect, protection and account-mismatch tests; authenticated operator controls | Not started |
| 4 | Futures portability | Second connector uses same bot interface; explicit dated contract, venue session, expiry and roll behavior; no silent substitution | Not started |
| 5 | Production release | Forward paper and broker test-account trials; alerts, backup/restore, kill-switch drills, runbook, operator sign-off; controlled live gate | Not started |

## Phase 1 implementation notes

- Starting point: `3412be0` on `main`. The proposed order-outcome commit `bf8f0460c573d39edef37646556be4e05dc9f626` has parent `3412be0` and is integrated as a direct child on the active implementation branch.
- Legacy journal and RAG tables are retained by migration; removing the old provider code must not drop user rows.
- CSV bars use UTC ISO-8601 timestamps (naive timestamps explicitly interpreted as UTC), strict OHLC validation, exact canonical/provider symbols, and per-dataset SHA-256 provenance.
- The initial pairs strategy requires every configured leg. A single-instrument EUR/USD dataset is importable, but must not be treated as a tradable pairs backtest; strategy support for the first autonomous paper bot is a later design/phase item.
- External provider entitlement, feed delay, usage terms, and a real vendor-sourced file are not assumed; certify the selected independent provider before Phase 2.

## Release-wide gates

- CI and local checks pass; connectors use deterministic contract fixtures and no test credentials.
- Compare against a deterministic baseline on unseen data and forward paper, with predeclared sample size and spreads/slippage/fees.
- Prove safe behavior on data, model, broker, and database failure; stale data and unknown submissions block new risk.
- Keep live account, instrument, broker, model, limits, hosting, and evaluation choices configurable until explicitly approved.
