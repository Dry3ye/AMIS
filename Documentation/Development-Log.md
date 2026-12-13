# Development log — AMIS historical research release

Persistent record of progress, decisions, test results and outstanding work.
Newest entry first. Every entry states what was verified and what was **not**.

Status legend: `done` = verified by a test or a command whose output is quoted;
`partial` = implemented but not yet exercised end to end; `open` = not started.

---

## 2026-12-13 — M5: data infrastructure, research protocol, AI tooling

Predecessor: the M0–M4 handoff. This entry covers the four objectives in the
follow-up brief. Full evidence: `Documentation/M5-Handoff.md`.

### Startpoint correction

M0–M4 worked without the ATOS Constitution, ADRs 005–008 or the overhaul brief,
which were absent from the workspace. They are now present and were read in
full. `Documentation/Reconciliation-2026-12-13.md` records the result: five
compliant areas (determinism/replay, typed events, forward migrations, no broker
authority in the model path, cost-aware manifests) and five real gaps (no
hypothesis enforcement, no explore/confirm separation, no trial ledger, no
provider infrastructure, no background jobs). M5 closes the last four; the first
is closed by `domain/research_protocol.py` plus a test asserting every
implemented model has a pre-registered hypothesis.

### Delivered

| Commit | Delivered |
|---|---|
| `a05d59b` | Reconciliation + M5 design note (documentation before code) |
| `bfd4dd0` | Provider adapters, M1 aggregation, provenance, hypotheses |
| `3b8d40e` | Evaluation, optimisation, walk-forward, Monte Carlo, sensitivity |
| `d8751aa` | Campaigns, jobs, budgets, AI tool registry, 10 API routes |
| `94635be` | Generated API contracts, target selection with real samples |
| `b69a10a` | Data verification, Pine parity harness, research CLI |

### Numbers

788 backend tests (was 490), 50 frontend, 92% coverage (was 91%), ruff and mypy
clean, `make check` green end to end.

### The defects that changed behaviour

1. **Anchored walk-forward folds looped forever** — the training window grew by
   zero each iteration. A test timeout found it; fixing it took the module's
   tests from 40 s to 0.19 s.
2. **A synthetic dataset could be promoted to `verified` by comparing it with
   itself** — the strongest-looking possible match and the weakest possible
   evidence. Guards now run before the comparison.
3. **`/jobs/resumable` was shadowed by `/jobs/{job_id}`** — static routes must
   precede parameterised ones.
4. **A repository method named `list` shadowed the builtin type.**
5. **The run payload was untyped**, so the generated contract described nothing
   for the endpoint the UI reads.

### What the analysis says about the fixture

Honest numbers, because a fixture proves software, not edge: expectancy is
−0.112 R with a 95% interval of [−0.82, +0.47] — it does not establish anything.
Every reordering of the ten trades loses money (shuffle P(loss) = 1.0). The edge
reaches zero at 0.775× costs, i.e. it is already negative at the base cost
model. None of this is a finding about markets; it is the pipeline reporting on
a synthetic series.

### Run id change and why it matters

The dataset spec gained `origin` (synthetic/imported/verified), which feeds the
manifest hash, so the demo run id moved from `run.4a11935566f6` to
`run.e2b88cd4deb7`. The fixture checksum `da19ad99…` and every financial figure
are unchanged — that is the check that the new field perturbed no result.

### Still blocked

**Signal-level Pine parity.** The brief references a Pine package; no `.pine`
file is in the repository. A harness, a diff classifier and a nine-item list of
the specific unknowns are delivered; a parity claim is not, and must not be made
until the reference is supplied.

---

## 2026-12-13 — API, web screens, target study, atomic persistence

Commits `5e07a9e`, `b3f96d1`, `5e618bd`, `b79101d`, `85c014d`, plus the handoff pack.

### Delivered

| Area | State | Evidence |
|---|---|---|
| Research API (`api/research_routes.py`) | done | 26 tests; import/preview/list/delete, run/create/read, trades CSV+JSON, zip export, target selection |
| Session lab screen | done | 10 frontend tests; form → run → persisted report → export |
| Market data screen | done | 7 frontend tests; validate-before-write, dataset list |
| Target study panel | done | 2 frontend tests; per-model candidate table with fallback reason |
| Target selection (`research/target_selection.py`) | done | 21 tests; re-simulates each multiple, drops boundary trades, refuses under 30 |
| Atomic run persistence | done | failed report write leaves 0 trades, 0 sessions, 0 reports |

### Verified numbers

* `make check` passes end to end: **485 backend**, **48 frontend**, build ok.
* Coverage **91 %** (5 328 statements, 460 missed), floor 80 %.
* `make demo-session` → `run.e2b88cd4deb7`: net −1.12284, 10 trades, coverage 0.185185.
* Target study on the fixture: every model reports `insufficient_samples` (4/2/6 training
  trades) and keeps 1.5R. That is the correct answer for this sample size.
* Screenshots captured in headless Chromium with 0 console errors.

### Defects found and fixed

1. **Failed report write left an exportable orphan ledger.** Trades and sessions were
   committed before the report. Now one transaction; verified 0/0/0.
2. **Targets were anchored to the signal close** (see the CLI-slice entry). Fixed with
   `target_anchor="entry"`; every fixture trade is now 1.491R–1.506R from its fill.
3. **Missing dataset returned 422 instead of 404** from the run service.
4. **Repeating an identical run raised an error**; runs are content-addressed, so a
   repeat is a replay. Returns the stored run.
5. **UI assumed report field names**: `max_drawdown` does not exist
   (`max_closed_drawdown`/`max_intrabar_drawdown`), and `strategy_version` is not the
   strategy id. Both rendered wrong values until checked against the stored JSON.
6. **`target_selection` called `simulate` five times** instead of four, and a
   late-bound closure in the service was waiting to select the wrong model.
7. **A cut before the data** said "no bars"; it now names the requested window and the
   actual data span.

### Teaching note for the next session

The screenshot review caught what the tests could not: a three-panel CSS grid pushed
the trade ledger into a 200 px column and duplicated the numbers. Layout needs a real
browser, and at least one pass at each screen after any grid change.

---

## 2026-12-13 — CLI delivery slice: one command from CSV to exported artefact

Commit `2f3b13d`. This closes the "…persisted report → export via one command"
requirement and turned up one execution defect that would have invalidated every
target-R comparison.

### Delivered

| Area | State | Evidence |
|---|---|---|
| `data import` CLI (preview + commit) | done | hand-run on a 4 536-row CSV → 200-row demo and full fixture both import; JSON output |
| `session backtest` CLI | done | `--use-fixture` and `--dataset-id` paths; both produce identical metrics for the same bars |
| `session export RUN_ID` | done | 6 tests; CSV totals reconcile with report totals to 1e-9 |
| `make demo-session` | done | 5 tests; isolated temp DB, prints every artefact path |
| Export module (`research/export.py`) | done | 98 % coverage; reads back from SQLite so export cannot drift from storage |

### Command sequence (copy-paste reproducible)

```bash
make demo-session                      # whole pipeline, temp DB, no setup

# or the explicit path:
python -m atos.cli data import --dataset-id ds.xau.5m --instrument-id XAUUSD \
    --csv fixture_xauusd_5m.csv --acknowledge-naive-utc --db-path /tmp/atos.db
python -m atos.cli session backtest --dataset-id ds.xau.5m \
    --spread 0.30 --slippage 0.05 --fee 0.05 --db-path /tmp/atos.db
python -m atos.cli session export run.2ecc0dab095d --output-dir ./exports --db-path /tmp/atos.db
```

### Verified numbers

* Backend: **438 tests pass**, coverage **91 %** (4 950 statements, 439 missed).
* `make demo-session`: 4 536 bars → `run.e2b88cd4deb7`, 10 trades,
  gross 3.87716 / costs 5.00 / **net −1.12284**, win rate 0.7, expectancy R 0.274591,
  coverage 0.185185 (London 7/27, NY 3/27).
* `data import` → `session backtest` → `session export` on the same CSV:
  `run.2ecc0dab095d`, net −1.12284 — identical to the fixture path, because the
  fixture is imported through the *same* service the API uses.
* Export reconciliation: `sum(net_pnl_usd)` in `trades.csv` == report `net_pnl`;
  `sum(spread+slippage+fees)` == report `total_costs`.

### Defect found and fixed: targets were anchored to the wrong price

The strategy computed the profit target from the **signal close**. Fills happen at
the **next open**, so a gap between the two silently changed the R multiple. In the
first demo export, a "1.5R" trade had entry 2400.43, stop 2399.95 (risk 0.48) and
target 2400.65 — only **0.46R** away. Every win rate, expectancy and target-R
comparison produced before this fix was measuring an unknown mixture of R levels.

`ExecutionPolicy.target_anchor` now defaults to `entry`: the stop (a structural
level) is untouched, and the target is re-expressed as the intended R multiple from
the executed entry. `signal_close` is retained for explicit comparison. Verified
across all 10 fixture trades: target distance is 1.491R–1.506R from entry, the
residual being tick rounding (`round_to_tick` prefers the protective side).

### Not verified

* Export has not been exercised against a **real broker feed**. Everything above is
  fixture-derived and is labelled as such in `manifest.json` (`demo.fixture_source`).
* The demo's dataset checksum is computed over the serialised CSV bytes, so it
  differs from the in-memory fixture checksum by construction — that is expected,
  not a mismatch.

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
