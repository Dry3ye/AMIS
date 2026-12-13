# Handoff — AMIS historical research release

**Prepared 2026-12-13 · branch `arena/c3cd4121-amis` · based on `b539b15226dee80fa6c9c7b1cf60d8616b883dc2`**

This document is the evidence pack the brief asks for: what was built, how to run it,
what the numbers actually are, and — just as important — what has **not** been
verified. Every figure below came from a command in this repository on this date.

> **Status in one line:** the offline research platform works end to end and is
> reproducible, but **no real broker feed has been loaded**. Every result quoted here
> comes from the labelled deterministic fixture. That distinction is preserved in the
> API (`is_fixture`), in the manifest (`dataset.is_fixture`) and in the UI (banner).

---

## 1. What a fresh checkout can do

```bash
make install          # venv + npm ci
make check            # lock check, lint, typecheck, 485 backend tests, 48 frontend tests, build
make demo-session     # import → validate → strategy → fills → report → export
```

`make demo-session` needs **no** database, no credentials and no network. It creates
a temporary directory, imports the fixture CSV **through the same service the API and
CLI use**, runs the experiment, and writes five artefacts:

| Artefact | What it proves |
|---|---|
| `demo.db` | the run is persisted: manifests, trades, sessions, report |
| `fixture_xauusd_5m.csv` | the exact bytes that were imported, hashed |
| `trades.csv` | the ledger read *back from SQLite*, not from memory |
| `report.json` | aggregate metrics as stored |
| `manifest.json` | provenance: checksums, config, cost model, bounds |

Copies of the last three from the run quoted below are committed in
`Documentation/evidence/demo/`.

### The explicit CLI path (same code, real files)

```bash
# 1. import (validates first; nothing is written unless it passes)
python -m atos.cli data import \
    --dataset-id ds.xau.5m --instrument-id XAUUSD \
    --csv fixture_xauusd_5m.csv --acknowledge-naive-utc --db-path /tmp/atos.db

# 2. run the session experiment and persist it
python -m atos.cli session backtest --dataset-id ds.xau.5m \
    --spread 0.30 --slippage 0.05 --fee 0.05 --db-path /tmp/atos.db

# 3. export the persisted run
python -m atos.cli session export run.2ecc0dab095d --output-dir ./exports --db-path /tmp/atos.db

# 4. target study (training window only)
python -m atos.cli session select-targets --dataset-id ds.xau.5m \
    --training-end 2026-01-20T00:00:00+00:00 --spread 0.30 --slippage 0.05 --fee 0.05

# 5. session calendar in exchange-local and Johannesburg time
curl -s 'http://127.0.0.1:8000/api/v1/research/sessions?reference=2026-01-05'
```

---

## 2. Sample run and its numbers

**Run id `run.e2b88cd4deb7`** — fixture, XAUUSD, 4 536 M5 bars, 27 weekdays
(2026-01-05 → 2026-02-10), spread 0.30, slippage 0.05/side, fee 0.05/fill.

| Metric | Value |
|---|---:|
| Bars | 4 536 |
| Trades | 10 |
| Gross P&L | +3.87716 |
| Total costs | 5.00000 |
| **Net P&L** | **−1.12284** |
| Win rate | 0.70 |
| Profit factor | 0.770122 |
| Expectancy | 0.274591 R |
| Max closed drawdown | 3.34901 |
| Max intrabar drawdown | 3.24082 |
| Sessions eligible | 54 |
| Sessions traded | 10 |
| Sessions skipped | 44 |
| Invalid windows | 0 |
| **Coverage** | **0.185185** |

By model: opening break 4 trades / +1.66543; sweep reclaim 6 trades / −2.78827;
trend pullback 0 trades under Auto priority (see the honesty note in §6).

By session: London 27 eligible / 7 traded (0.259259); New York 27 eligible / 3 traded
(0.111111); 1 both-session day.

**Dataset checksum:** `da19ad99ad1bd73d8600ca4393be1394c4f4cd035b3d5535d14d11fdc28d20d2`
(SHA-256 over the exact CSV bytes).

**Reproducibility:** the same inputs produce the same `run_id` from two independent
databases — asserted in `tests/test_session_service.py` and repeated by the demo test.
Because runs are content-addressed, repeating a request **replays** the stored run
rather than duplicating it.

---

## 3. Commits

| Commit | Scope |
|---|---|
| `ce108b4` | M0: baseline record, ADR-009 research contracts, session hypothesis v1 |
| `99596d1` | M1–M3: trusted import, execution/accounting, session models (20 files) |
| `2f3b13d` | CLI delivery slice: `demo-session`, run export, entry-anchored targets |
| `5e07a9e` | API: datasets, runs, trades and export endpoints |
| `b3f96d1` | Web: session lab and market data screens |
| `5e618bd` | Target selection on training bars (1R/1.5R/2R/2.5R) |
| `b79101d` | Persistence fix: one transaction for ledger + report |
| `85c014d` | Web: target study panel |
| `6947e0a` | Handoff evidence pack and dev log |
| `52491a1` | Demo manifest names its own run |
| `faa535c` | Session calendar endpoint and Johannesburg display |

59 files, ~11.8k insertions across the branch.

### Changed paths of note

```
backend/atos/services/imports.py          import orchestration (CLI + API share it)
backend/atos/services/session_backtest.py run service, replay, target selection
backend/atos/services/dataset_spec.py     versioned dataset spec
backend/atos/domain/bar_validation.py     gap classification (closure vs missing)
backend/atos/domain/sessions.py           London/NY windows, DST via zoneinfo
backend/atos/research/session_sim.py      fills, costs, accounting
backend/atos/research/session_report.py   aggregation
backend/atos/research/export.py           trades.csv / report.json / manifest.json
backend/atos/research/target_selection.py 1R…2.5R comparison
backend/atos/research/demo.py             one-command offline demo
backend/atos/strat/session/               indicators, config, rules, strategy
backend/atos/api/research_routes.py       /api/v1/research/*
backend/atos/db/migrations/005_session_research.sql
frontend/src/pages/SessionLab.tsx, Data.tsx
frontend/src/{api,types}.ts, styles.css, App.tsx, components/Layout.tsx
```

---

## 4. Database and migrations

One forward migration was added: `backend/atos/db/migrations/005_session_research.sql`
(creates `dataset_specs`, `run_manifests`, `run_trades`, `run_sessions`, `run_reports`).
It is additive; no existing table is altered or dropped.

* **Upgrade:** start the API (`make dev-api`) or run any CLI command. The migration
  runner is idempotent and records applied versions in `schema_version`.
* **Backup before upgrading:** copy the SQLite file while the app is stopped
  (`cp atos.db atos.db.bak`). WAL mode means a hot copy needs
  `sqlite3 atos.db ".backup atos.db.bak"` instead.
* **Rollback:** delete the five new tables; nothing older depends on them.
* **The demo never touches your database** — it uses a temporary directory.

---

## 5. Test and quality evidence

```
backend:   490 passed             coverage 91% (floor 80%)
frontend:  50 passed
ruff:      clean (126 files)
mypy:      clean (86 files)
```

Coverage floor is 80% (`make test-backend` enforces it). Key modules:
`session_report` 100%, `execution_costs` 100%, `session_fixtures` 96%,
`session_sim` 91%, `imports` 84%.

Legacy behaviour is preserved and still covered: the pairs backtest reproduces the
golden fixture exactly (bars 390, fills 12, trades 6, P&L 101.45, win rate 0.166667,
profit factor 2.234636, drawdown 82.17), as do the replay, journal, connectivity and
read-only MT5 monitor tests.

Screenshots: `Documentation/evidence/ui-session-lab.png`,
`ui-session-form.png`, `ui-target-study.png`, `ui-data.png`. All four were captured in
headless Chromium against a live loopback server with **zero console errors**.

---

## 6. Defects found and fixed (worth reviewing)

These were found by running the thing, not by reading it. Each is worth a reviewer's
attention because each changed a number.

1. **Targets were anchored to the signal close, not the fill.** A "1.5R" trade with
   entry 2400.43, stop 2399.95 had its target 0.46R away after a gap at the next open.
   Every win rate and expectancy measured before this fix was measuring an unknown mix
   of R levels. `ExecutionPolicy.target_anchor` now defaults to `entry`; the stop is
   untouched because it is a structural level. All 10 fixture trades now land within
   1.491R–1.506R of entry (residual is tick rounding).
2. **A failed report write left orphaned trades.** The ledger, sessions and report were
   written in three transactions. Patching the report write to fail produced a `failed`
   run that still had 10 trades and 54 sessions attached — exportable, and disagreeing
   with the report. Now one transaction: verified 0/0/0 rows left behind.
3. **Weekend gaps were counted as missing data** (54 bars per weekend) because every
   in-window slot was treated as required. A gap crossing session days is now a
   scheduled closure; only intra-day holes are missing data.
4. **A missing dataset returned 422** from the run service. It is a 404: the request is
   well formed, the dataset does not exist.
5. **Repeating a run raised an error.** Research runs are content-addressed, so a repeat
   is a replay; the service now returns the stored run instead of failing or duplicating.
6. **`DatasetSpec` rejected a blank `dataset_id`**, which made every `preview()` fail
   before an id was assigned.
7. **`rolling_extreme(kind=...)` silently returned the minimum** for any unrecognised
   kind; it now raises.
8. **Report field names in the UI were assumed, not checked** (`max_drawdown` instead of
   `max_closed_drawdown`), which rendered "—" for a value that existed.

Two performance fixes came out of profiling: `SessionWindow` rebuilt `ZoneInfo` on
every `contains()` call (~100k/run) and is now cached; `SessionStrategy` rebuilt
`bars[:index]` per bar (quadratic) and now keeps bounded deques. The fixture test module
went from ~40s to **3.3s** (18 tests, measured on this commit) with behaviour verified
identical at the time of the change.

---

## 7. Unverified assumptions — read before trusting any number

1. **No real broker data has ever been loaded.** The fixture is synthetic. It cannot
   validate broker conventions, spread behaviour, contract economics or data quality
   against a real feed. Treat every quoted result as a pipeline check, not a result.
2. **The fixture's trade count is small** (10 trades over 54 eligible sessions). Target
   selection correctly refuses to choose below 30 training trades per model and keeps
   the 1.5R fallback. That is the honest outcome, not a failure — but it means target
   selection has never actually selected anything on this data.
3. **Under Auto priority, trend pullback produced no trades.** Auto runs opening break
   first and only falls through when it does not qualify. This is *not* evidence the
   model is weak. Compare models with isolated runs (`--single-model` or one `--model`).
4. **The session arithmetic is checked against the brief, not against Pine output.**
   Warm-up 60, ATR(14) Wilder, 48-bar range, 12-bar extremes and efficiency, EMA20/50,
   the window 4–15 for opening break, and the stop/target rules are implemented from the
   written specification. Byte-level parity with the original Pine has not been tested;
   the brief asks for price/indicator differences to be documented before claiming parity,
   and they have not been.
5. **Johannesburg display covers session windows only.** The session lab shows each
   window in exchange-local time plus Africa/Johannesburg time for a reference day
   (`GET /research/sessions?reference=`), verified for winter and summer
   (`10:00–18:30` vs `09:00–17:30` for London). Individual bar timestamps, trade times
   and the run manifest still render in UTC. The brief asks for local time more
   broadly; that part is incomplete.
6. **US30 and US100 economics are modelled, not broker-confirmed.** They are declared as
   *cash* index CFDs with a 1.0 multiplier, tick 1.0 and 0.25 respectively, step 0.01
   (`domain/research_instruments.py`), which is a stated choice rather than a ticker
   lookup. Futures-style contracts with a cash multiplier would change every P&L figure.
   Confirm against the broker before trusting an index result. No index dataset has been
   loaded, so neither has been exercised beyond unit tests.
7. **Target selection is in-sample.** It reports what would have paid best on the
   training window. A test proves the holdout cannot move the choice, but no walk-forward
   study has been run across the three instruments.
8. **Performance figures are fixture-only** (4 536 bars). A multi-year M5 dataset is
   ~100× larger and has not been loaded; memory and runtime at that size are untested.
9. **`make check-lock` and the packaging step were run at baseline but not re-run** after
   the final commit. The dependency set did not change on this branch; `mypy` gained the
   pydantic plugin (config only, no new package).
10. **The reference documents `ATOS-Constitution.md`, ADRs 005–008 and `sources.csv`
    were not present in the workspace.** Decisions were made against `ADR-009`, the brief
    and the existing code. If those documents exist upstream, this branch should be
    re-checked against them.

---

## 8. What is deliberately not here

Per the brief: no broker order routing, no external deployment, no credential collection,
no autonomous trading. The API binds loopback in `make dev-api`, the MT5 surface remains
read-only and rejects submissions, and live execution is reported as unavailable in the
UI header.

Also not done, and out of the milestones 0–4 scope: a real historical data provider,
walk-forward batches, cost sensitivity sweeps, day-block uncertainty, background jobs,
and paper streaming.
