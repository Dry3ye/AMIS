---
title: ATOS Beta Test Plan — Master Roadmap
purpose: Master roadmap from charter to beta testing machine.
category: Planning
tags: [planning, roadmap, beta]
created: 2026-08-06
updated: 2026-08-06
status: superseded
---

# ATOS Beta Test Plan

> **Superseded for current scope.** The authoritative phase gates are in [[AMIS-Production-Roadmap]]; this historical plan predates the autonomous-bot decision in ADR-008.

## Summary

Local-first ATOS platform on Windows (Option A: single-process). FastAPI serves built React frontend. MT5 + LM Studio native on host. No Docker.

## Phases

| # | Phase | Deliverable | DoD | Status |
| --- | --- | --- | --- | --- |
| 0 | Project Chassis | Monorepo scaffold, backend health check, frontend placeholder | `uvicorn atos.main:app` OK; `npm run build` works | ✅ Done |
| 1 | Canonical Foundation | ADR-006 events, ADR-007 SQLite, domain entities, config | Schema migration runs; entity tests pass | ✅ Done |
| 2 | Deterministic Kernel | Event bus, pipeline, risk gate, execution planner | Unit tests pass; determinism proven | ✅ Done |
| 3 | Runtime Contexts | Sim exchange, backtest/replay/live runtimes, MT5 adapter | Backtest E2E; replay parity; MT5 demo connect | ✅ Done |
| 4 | Persistence | Event log, dataset registry, run tracking | Backtest writes event log; queries work | DONE |
| 5 | P0 Strategy | `strat.statarb.pairs` | Module loads; emits Intents; backtest runs | DONE |
| 6 | Research Harness | Cost model, CLI backtest, metrics | CLI produces metrics; deterministic | ✅ Done |
| 7 | Backend API | FastAPI + WebSocket | Endpoints tested | ⬜ |
| 8 | Frontend | React dashboard (7 pages) | Launch backtest from UI | ⬜ |
| 9 | AI Subsystem | Prompt Library, RAG, LM Studio | Citations; no AI→exec path | ⬜ |
| 10 | Journal/Analytics | Auto journaling, metrics, AI review | Closed trade → journal entry | ⬜ |
| 11 | Testing | Golden fixtures, parity, coverage | >90% kernel/risk/exec; parity pass | ⬜ |
| 12 | Deployment | `setup.bat`, `run_prod.bat`, docs | Fresh install < 30 min | ⬜ |
| 13 | Beta Execution | Scenarios, data prep, acceptance | All scenarios pass | ⬜ |

## Phase 1 — Canonical Foundation (Completed)

ADR-006 (Canonical Event Schema) and ADR-007 (SQLite Local-First Persistence)
approved and implemented:

- **Domain entities** — `instrument.py`, `hypothesis.py`, `intent.py` with
  immutable lifecycle transitions (version-bumped state changes)
- **Canonical events** — `DomainEvent` base + typed events
  (`market.data`, `intent.created`, `intent.admitted`, `intent.rejected`,
  `hypothesis.created`) per [[ADR-006-Canonical-Event-Schema]]
- **SQLite persistence** — `EventStore` with append-only event log,
  replay-by-aggregate, deterministic full-stream replay per
  [[ADR-007-SQLite-Persistence]]
- **Migrations** — versioned runner at `backend/atos/db/migrate.py`,
  migration `001_initial.sql` creates `event_log` + `schema_version`
- **Config** — `Settings` dataclass (`repo_root` / `data_dir` / `db_path`)
- **CLI** — `atos db init` runs migrations (verified: created
  `data/atos.db`)
- **Tests** — 17 tests passing across domain entities, events, migration,
  and EventStore; `setup.bat` now runs `db init` as step 5/5

**Verification:** `cd backend; ..\.venv\Scripts\python -m pytest -q` → `17 passed`.
`atos db init` → `Schema migrated -> data\atos.db`.

## Phase 2 — Deterministic Kernel (Completed)

Implements [[ATOS-System-Kernel]] + [[Core-Step-Pipeline]] with full
determinism guarantees per [[ADR-003-Deterministic-Trading-Engine]]:

- **Injected clocks** — `time.py`: `Clock` ABC with `WallClock` (live),
  `VirtualClock` (deterministic step-advancing backtest/replay), and
  `FixedClock` (tests). Kernel never reads the wall clock directly.
- **Deterministic EventBus** — `bus.py`: single-writer FIFO dispatch with
  canonical ordering (heap-ordered envelopes), idempotent subscription,
  pending/processed counters.
- **Pure risk gate** — `risk.py`: `RiskGate.admit(intent, notional) →`
  `Admit | Reject(reason_code)` enforcing str/limits (max open intents, max
  intent notional, max net exposure, allowed strategies); `settle()`
  reduces exposure deterministically.
- **Execution planner** — `execution.py`: admitted Intent → `ExecutionPlan`
  (order type derived deterministically: stop/target → STOP/LIMIT,
  otherwise MARKET; quantity from intent `qty_rule`; carries
  `hypothesis_id` + `strategy` for the audit trail).

**Verification:** `cd backend; ..\.venv\Scripts\python -m pytest -q` →
`31 passed` (`+14` kernel tests: clocks, bus determinism, risk limits,
planner).

## Phase 3 - Runtime Contexts (Completed)

Implements the three deterministic runtime contexts per Runtime-Contexts and
the conservative P0 fill model per Engine-Research-Replay-Backtest:

- Extended canonical events (market.bar, order.submitted/filled/rejected)
- Execution package: cost model, simulated exchange (bar-driven fills,
  no-lookahead), MT5 adapter stub
- Runtime composition roots: BacktestRuntime, ReplayRuntime, LiveRuntime
- No-lookahead guarantee: plans submitted on bar N fill on bar N+1 only
- 6 new tests: market/limit/stop fills, risk exposure settle, backtest-replay
  parity, MT5 adapter contract

Verification: `cd backend; python -m pytest tests -q` -> `37 passed`.

## Phase 4 — Persistence (Completed)

Implements event-log persistence, the dataset registry, and run tracking per
[[ADR-006-Canonical-Event-Schema]] and [[ADR-007-SQLite-Persistence]]:

- **Migration 002** (`002_datasets_runs.sql`) — adds `datasets` and `runs`
  tables plus `event_log.run_id` for scoping events to a run
- **EventStore scoping** — `append(..., run_id=...)` and `events_by_run()`
  to query a run's event stream; existing replay APIs unchanged
- **DatasetRepository** — register/get/list market datasets (id, symbol,
  timeframe, source, row count, time range, checksum)
- **RunRepository** — start/finish/fail/get/list lifecycle for backtest,
  replay, and live runs; status transitions running -> completed/failed;
  metadata merged (JSON) on completion
- **Runtime integration** — `BaseRuntime` constructs once-per-process
  EventStore + RunRepository; backtest/replay create a run record on
  `start()` and finish/fail it on completion with metrics in metadata
- **CLI** — `atos dataset register|list` and `atos run list|show`;
  verified end-to-end against a scratch SQLite DB
- **Row factory** — repository reads auto-deserialize `metadata` JSON

**Verification:** `cd backend; python -m pytest tests -q` -> `39 passed`
(+2 persistence tests: repository + EventStore scoping).

## Phase 5 — P0 Strategy (Completed)

Implements the P0 pairs module `strat.statarb.pairs` per
[[Strategy-Family-Statistical-Arb]] + [[StatArb-ATOS-Module-Architecture]],
plugged into the existing deterministic Core-Step-Pipeline:

- **Module** — `atos/strat/statarb/pairs/__init__.py`: `StatArbPairs`,
  a callable implementing the `StrategyHook (state, event) -> list[Intent]`
  contract (`runtime/base.py`). Accumulates per-symbol closes from
  `market.bar`; after both legs reach `lookback`, computes rolling beta,
  spread `S = P_A - b*P_B`, and z-score; emits exactly 2 Intents per pair
  position (entry legs, direction-aware exit legs).
- **Signals** (pure, deterministic) — `spread.py` (rolling spread + z-score),
  `cointegration.py` (beta: `fixed`=1.0 or `ols` slope), `entry_exit.py`
  (entry |z|>=z_entry; exit |z|<=z_exit or |z|>=z_kill).
- **Config** — `config.py` PairsConfig frozen dataclass; `manifest.yaml`
  declares identity, defaults (XAUUSD/XAGUSD, lookback=100, z thresholds,
  qty_rule, notional).
- **Intents** — carry `strategy="strat.statarb.pairs"`, `hypothesis_id`,
  qty_rule, rationale, `notional_usd` metadata; admitted by existing
  RiskGate (strategy whitelisted at `risk.py`), planned + filled by the
  SimulatedExchange next-bar no-look-ahead path.
- **Docs** — `docs/module.md`: mechanism, determinism, config table,
  promotion path (ADF/Johansen screening stays in the research harness,
  Phase 6).
- **Tests** — `tests/test_statarb_pairs.py`: beta (fixed + OLS),
  known z-score, entry/exit/kill thresholds, direction-balanced round-trip
  emission, golden pipeline E2E through `BacktestRuntime` with
  determinism check (repeated runs -> identical price/qty fills).

**Verification:** `cd backend; python -m pytest tests -q` -> `44 passed`
(+5 statarb tests; prior 39 unchanged, all green).

## Phase 6 — Research Harness (Completed)

Implements the strategy-outcome layer from [[Expectancy-Sharpe-and-Metrics]]
— net-of-cost PnL, expectancy, Sharpe, max drawdown, profit factor — wired
end-to-end into a deterministic CLI backtest:

- **Enriched fills** — the runtime fill tuple now carries
  `(plan_id, symbol, side, price, qty)` in chronological order, giving the
  analytics layer everything it needs to reconstruct per-symbol round trips
  (added `symbol` + `side` to the prior 3-tuple). Consumers updated:
  `test_runtime.py`, `test_statarb_pairs.py` golden-pipeline assertions.
- **Metrics module** — `atos/research/metrics.py`: `Trade` (closed round trip
  on one symbol; long = exit>entry, short = entry>exit),
  `pair_fills()` (pairs opposite-side fills per symbol, drops unclosed
  legs), `compute_metrics()` → `Metrics` (`trade_count`, `total_pnl`,
  `expectancy`, `win_rate`, `payoff_ratio`, `profit_factor`, `sharpe`,
  `max_drawdown`, `turnover`), with `as_dict()` returning schema-safe
  rounded floats.
- **Synthetic harness** — `atos/research/synthetic.py`:
  deterministic cointegrated XAUUSD/XAGUSD series shaped exactly like the
  phase-5 golden pipeline (flat @ joint → spike → reversion). The flat
  section uses identical legs so the rolling z stays at 0 — no spurious
  entries; the 4-sigma spike drives the entry and the reversion the exit.
- **CLI** — `atos backtest [--seed N] [--n-flat N]` builds a
  `BacktestRuntime` over synthetic bars with `StatArbPairs(PairsConfig())`,
  runs the full Core-Step-Pipeline, and prints bars/fills plus the metric
  stack — a reproducible one-command research run.
- **Cost-aware** — fills flow through the existing
  `SimulatedExchange` → `CostModel` (spread + commission), so every metric
  is net of costs.
- **Tests** — `tests/test_research.py`: round-trip pairing (short/long/
  unclosed-leg), known metrics (PnL, expectancy, win rate, payoff, profit
  factor, max DD), schema-safe rounding, deterministic synthetic shape,
  interleaved bars, golden backtest producing profitable round trips, CLI
  output, unknown-command exit behavior.

**Verification:** `cd backend; python -m pytest -q` -> `54 passed`
(+10 research tests; prior 44 unchanged, all green).

## References

- [[ATOS-Constitution]]
- [[ADR-001-Platform-Not-Bot]]
- [[ADR-002-AI-Is-Not-The-Trader]]
- [[ADR-003-Deterministic-Trading-Engine]]
- [[ADR-004-Strategy-Family-Priority]]
- [[ADR-005-Hypothesis-First-Research-Protocol]]
- [[ADR-006-Canonical-Event-Schema]]
- [[ADR-007-SQLite-Persistence]]
- [[Expectancy-Sharpe-and-Metrics]]

## Related

- [[Knowledge-MOC-Home]]
- [[Engine-Research-Index]]