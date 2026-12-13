# Development log — AMIS historical research release

Persistent record of progress, decisions, test results and outstanding work.
Newest entry first. Every entry states what was verified and what was **not**.

Status legend: `done` = verified by a test or a command whose output is quoted;
`partial` = implemented but not yet exercised end to end; `open` = not started.

---

## 2026-12-13 — M1–M3 core: trusted import, execution/accounting, session models

### Delivered

| Area | State | Evidence |
|---|---|---|
| CSV import service (`atos/services/imports.py`) | done | `tests/test_session_imports.py` — 28 tests; preview/import parity, atomic rollback, limits, checksums, restart |
| Dataset spec + repository (`services/dataset_spec.py`, `db/spec_repository.py`) | done | spec fields asserted in tests; `dataset_specs` table from migration 005 |
| Bar validation (`domain/bar_validation.py`) | done | malformed/duplicate/misaligned/incomplete/mixed-provider/gap tests; scheduled closures separated from missing data |
| Session calendar (`domain/sessions.py`) | done | London 08:00–16:30, NY 09:30–16:00 local, weekdays, DST via `zoneinfo`; zone + bounds cached |
| Execution costs (`research/execution_costs.py`) | done | 100 % coverage; adverse fills both sides, no double charge on bid/ask datasets |
| Session simulator (`research/session_sim.py`) | done | 91 % coverage; hand-check exact (gross 30 / net 28 / risk 20 / net R 1.4), mirror short, gap, ambiguity, expiry, end-of-data |
| Session report (`research/session_report.py`) | done | 100 % coverage; zero denominators → `null`, closed vs intrabar drawdown, coverage over eligible sessions |
| Session models (`strat/session/*`) | done | 33 rule/config tests; every threshold pinned |
| Fixtures (`research/session_fixtures.py`) | done | 96 % coverage; deterministic, DST-aware, 9 verified scenarios |
| Run service (`services/session_backtest.py`) | done | 14 service tests; deterministic run id, persisted manifest/trades/sessions/report |

### Verified numbers

* Backend: **424 tests pass**, coverage **91 %** (floor 80 %).
* Fixture demo run: 4 536 bars, 27 weekdays, 10 trades, both sessions, `invalid_window` 0.
* Determinism: identical `run_id` from two independent databases.
* Hand-check: long 100→103, qty 2, ×5, stop 98, $2 fees → gross $30.00, net $28.00,
  price-only risk $20.00, net R **1.40** — matches the brief exactly.

### Defects found and fixed while testing

1. `DatasetSpec` rejected a blank `dataset_id`, which made `ImportService.preview()`
   unusable. The id is now assigned at commit time; preview resolves everything else.
2. Weekend/holiday gaps were counted as **missing data** (54 bars per weekend),
   because the classifier treated every in-window slot as required. A gap that
   crosses session days is now a scheduled closure; only intra-day holes are
   missing data.
3. `rolling_extreme(kind=...)` silently returned the minimum for any unrecognised
   kind. It now raises.
4. `SessionConfig` rebuilt from persisted JSON kept lists instead of tuples, so
   `to_dict()` no longer round-tripped. `__post_init__` normalises both.
5. `session_report` counted `unobserved` sessions as eligible for coverage,
   inflating the denominator. `invalid_window` and `unobserved` are now excluded.
6. `execution_costs.fill_price` contained a dead expression (`multiplier * quantity`).

### Performance

* `SessionWindow` rebuilt `ZoneInfo` on every `contains()` call (≈100 k calls per
  run). Zones and per-day bounds are now `lru_cache`d.
* `SessionStrategy` rebuilt `bars[:index]` tuples on every bar (quadratic). It now
  maintains bounded deques of completed history; the rules only ever read the tail.
  Verified behaviour-preserving: identical trade list before and after.
* Net effect: fixture test module 40 s → 1.8 s.

### Design decisions

* **Fixtures verify themselves.** Each scenario is replayed through the real
  simulator with only its model enabled; if the intended trade does not occur the
  builder raises. A fixture cannot silently stop testing what it claims.
* **Scenario slots are sessions, not bar indexes.** `segment_start()` resolves the
  UTC open through `zoneinfo`, so a July fixture still lands on the London open.
* **Auto mode is fixed priority** (breakout → pullback → sweep). Because auto picks
  one model per session, model comparison runs each model separately over the same
  fixture. This is now asserted rather than assumed.
* **Import is timeframe-agnostic; the M5 gate lives at run selection.** A 1 h
  dataset is legitimate reference data even though `strat.session.m5` refuses it.

### Open / not yet done

* CLI `session backtest` and `data import-csv` subcommands are not wired (service exists).
* API routes for datasets/runs/export are not wired.
* `make demo-session` target does not exist yet.
* Frontend has no screens for import/run/export.
* Pine parity is **not** claimed: no side-by-side indicator comparison recorded.
* No real broker feed — fixtures only. Every report says `source: fixture`.
