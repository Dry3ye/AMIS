# M5 Handoff — Data infrastructure, research protocol, AI tooling

**Date:** 2026-12-13 · **Base:** `6fdee70` (merge of PR #6) · **Branch:** `arena/4fcd4afe-amis`
**Predecessor:** `Documentation/Handoff.md` (M0–M4)

This milestone delivers the four objectives in the follow-up brief: real-data
infrastructure, quantitative research infrastructure, AI integration
preparation, and the verification items. It starts from the reconciliation in
`Documentation/Reconciliation-2026-12-13.md`, which read the ATOS Constitution,
ADRs 005–008 and the overhaul brief in full (they were absent during M0–M4).

---

## 1. Headline numbers

```
backend:   788 passed             coverage 92% (7615 statements, 644 missed)
frontend:  50 passed
ruff:      clean (151 files)
mypy:      clean (103 files)
make check: passes end-to-end (lock, contracts, lint, typecheck, tests, build)
```

M0–M4 baseline was 490 backend / 50 frontend. This milestone adds **298 tests**
and lifts coverage from 91% to 92%.

**Demo run id changed** from `run.4a11935566f6` to **`run.e2b88cd4deb7`**.
Reason: the dataset spec gained an `origin` field, and the spec feeds the
manifest hash. Every financial figure and the fixture checksum `da19ad99…` are
**unchanged** — which is the check that the new field perturbed no result.
Determinism verified: repeated runs reproduce `run.e2b88cd4deb7` exactly.

---

## 2. Commits

| Commit | Scope |
|---|---|
| `a05d59b` | Reconciliation against Constitution/ADRs 005–008/brief, M5 design note |
| `bfd4dd0` | Provider adapters, M1 aggregation, provenance, hypothesis records |
| `3b8d40e` | Evaluation, bounded optimisation, walk-forward, Monte Carlo, cost sensitivity |
| `d8751aa` | Campaigns, background jobs, budgets, AI tool registry |
| `94635be` | Generated API contracts, real target-selection coverage |
| `b69a10a` | Data verification, Pine parity harness, research CLI |

Each is independently reviewable; each landed its design note before its code,
per the Constitution's "Documentation First" rule.

---

## 3. Objective 1 — Real market data infrastructure

| Requirement | Where | Status |
|---|---|---|
| Automated historical acquisition | `data/providers.py` | adapters + registry; no network in CI |
| Free/authorised providers | `CsvFileAdapter`, `StooqAdapter` | CSV works offline; Stooq contract-tested, unreachable from build env |
| Multiple interchangeable adapters | `ProviderRegistry` | capability negotiation, offline-first ordering |
| XAUUSD / US30 / US100 priority | `domain/research_instruments.py` | the three research markets |
| Incremental downloads, caching, recovery | `DownloadCursor`, `dedupe()`, `content_hash()`, `data_downloads` table | resumable, deduplicated, immutable revisions |
| Deterministic M1 aggregation | `data/aggregation.py` | UTC bucketing, completeness-or-nothing |
| CFD vs index vs futures proxy | `_RESEARCH_INSTRUMENTS` vs `_FUTURES_PROXIES` | separate registries; `substitute()` refuses mixing |
| Timezone/missing-candle/spread/spec validation | `domain/bar_validation.py` (pre-existing) + provenance | scheduled closures separated from missing bars |

**The honest status: no provider is reachable from this environment.** All
outbound market-data hosts return connection failures. The CSV adapter is the
only path that works end to end, and it is the one the demo uses. The Stooq
adapter is complete and contract-tested with an injected transport; it has never
made a real request.

**Two things worth a reviewer's attention:**

- **A partial aggregation bucket is dropped, never filled.** The alternative —
  forward-filling a missing minute — fabricates a high/low that every later
  stop-touch depends on. `rejected_buckets` is reported so the loss is visible.
- **Futures proxies carry different multipliers** (YM 5×, NQ 20×) from the cash
  CFDs (1×). Merging them would rescale every P&L figure silently, which is why
  they are a separate registry that simulation paths cannot load.

---

## 4. Objective 2 — Quantitative research infrastructure

| Requirement | Where | Note |
|---|---|---|
| Independent strategy evaluation | `research/evaluate.py` | imports nothing from the simulator |
| Bounded parameter optimisation | `research/optimize.py` | grid size checked against a hard ceiling *before* simulating |
| Walk-forward testing | `research/walkforward.py` | rolling and anchored folds with an embargo |
| Monte Carlo + cost sensitivity | `research/montecarlo.py`, `research/sensitivity.py` | seeded; shuffle vs bootstrap reported separately |
| Point-in-time features | `research/pointintime.py` | a view that physically cannot serve a future index |
| No look-ahead / leakage | structural | `PointInTimeView`, embargo, optimiser receives only the training slice |
| No repeated holdout optimisation | `SealedHoldout` | ADR-005 §2 one-shot confirmation, enforced mechanically |

**Design decisions a reviewer might otherwise have to reconstruct:**

- **Profit factor is `None`, not a large number, when nothing lost.** An infinite
  PF is not a result, and substituting 999 would rank it above a genuinely good
  strategy. The same rule applies to every zero-denominator metric.
- **Day-block resampling alongside trade resampling.** For a strategy trading
  both London and New York, ten trades are not ten independent draws. The
  `scheme="day"` option keeps same-day dependence.
- **Every trial is kept.** A search interrupted by budget or cancellation
  returns its trials; hiding them would be exactly the selective reporting
  ADR-005 §4 forbids. `overfitting_ratio()` flags a best point far above the
  grid median — the cheapest early warning of a noise fit.
- **Sensitivity is labelled `rescored` or `resimulated`.** Rescoring scales
  recorded costs; it cannot change which trades happen. Reporting them as the
  same thing would overstate robustness wherever a cost filter exists.

---

## 5. Objective 3 — AI integration preparation

| Requirement | Where | Note |
|---|---|---|
| Typed internal tool registry | `research/tools.py` | 8 tools, schema-validated |
| Existing capabilities as service functions | `build_registry(...)` | injected, so no `services` import from `research` |
| Persistent campaigns + ancestry | `db/campaign_repository.py` | `parent_campaign_id`, `parent_run_id` |
| Background job management | `services/campaigns.py` | queued → running → terminal, guarded in SQL |
| Cancellation, checkpoints, budgets | `BudgetTracker`, `checkpoint` | checked before each trial; checkpoint per fold |
| OpenAI / Ollama compatibility | `to_openai()`, `to_ollama()` | `GET /api/v1/research/tools` emits both |

**Safety is structural, not prompt-based.** `ToolSpec` rejects `kind="execute"`
at construction, and `assert_no_execution_tools()` enumerates the registry in a
test — a convenience `place_order` helper cannot land quietly. The only
`submit` tool enqueues bounded work inside a campaign whose budget it cannot
raise. This is ADR-008 §2 made into code.

**Budgets are checked before work, not estimated after.** Running out is a
terminal state (`budget_exhausted`), not an error: a job that stops honestly at
its limit is more useful than one that silently exceeds it.

---

## 6. Objective 4 — Verification

| Requirement | Status |
|---|---|
| Preserve the existing regression suite | **788 passed**, M0–M4's 490 all still green |
| Generated frontend API contracts | `scripts/gen_api_contracts.py` → `frontend/src/contracts.ts`; `make check-contracts` fails on staleness |
| Test actual target selection with sufficient observations | **done** — 10 new tests drive the selecting path with 30–40 qualifying trades |
| Signal-level Pine parity | **blocked** — the Pine source is not in the repository. A harness exists; no parity claimed. |
| Validate imported data against independent evidence | **done** — `services/verification.py`, with refusals pinned by test |
| Preserve synthetic/imported/verified distinction | **done** — `domain/provenance.py`, one-way evidenced promotion |

### 6.1 What the contract work found

The generated contract initially described **nothing** for `/runs/{id}` — the
exact payload the UI reads — because those endpoints returned untyped `dict`s.
The check that was supposed to catch a `max_drawdown` rename could not have.
Added `TradeRow`, `SessionRow`, `RunManifest`, `RunReport`, `RunDetail` response
models. Payload shapes unchanged; only now they are declared.

### 6.2 Target selection now actually selects

The demo fixture has 4/2/6 training trades per model, so M0–M4 only ever
exercised the *fallback* branch. That proved refusal worked but left the
choosing untested. New tests supply 30–40 qualifying trades and verify: the
selecting branch, the 30-vs-29 boundary, boundary-crossing discard counts, the
tie-break, determinism, and the headline guarantee — **changing holdout prices
leaves the training choice identical**.

### 6.3 Pine parity: blocked, and said so

The brief states the companion package includes the Pine code. **No `.pine`
file is in this repository**, and the model definitions survive only as prose.
`Research/Quant-Process/Session-Model-Pine-Differences.md` records every
threshold's source and the **nine specific unknowns** (ATR seeding, zero-denominator
ER, session bar numbering, tick rounding order, reservation origin, cost filter
semantics, overlap priority, warm-up scope).

`run_parity(None, ...)` returns `status="reference_missing"` with that list —
never an empty diff called a pass.

---

## 7. Defects found and fixed in this milestone

1. **Anchored walk-forward folds looped forever.** `rolling_folds(anchored=True)`
   grew the training window by zero each iteration, emitting identical folds
   until the process was killed. Found by a test that timed out (40 s → 0.19 s).
2. **A synthetic dataset could be promoted to `verified` by self-comparison.**
   `research verify` with the fixture as both candidate and reference produced a
   perfect match and promoted it. A perfect match with itself is the weakest
   evidence, not the strongest. Now refused before any comparison runs; three
   regression tests pin it.
3. **`/jobs/resumable` was shadowed by `/jobs/{job_id}`.** Static routes must be
   declared before parameterised ones; it answered "job not found: resumable".
4. **A repository method named `list` shadowed the builtin type** inside the
   class body, breaking type annotations. Renamed `list_all`.
5. **Duplicate campaign ids returned 422 (malformed) instead of 409 (conflict).**
6. **The run payload was untyped**, disabling the contract check for the one
   endpoint the UI actually reads (§6.1).

---

## 8. Reproducible commands

```bash
# Setup
make install

# Everything
make check                     # lock + contracts + lint + typecheck + tests + build

# Offline demo (fixture, isolated temp DB)
make demo-session              # -> run.e2b88cd4deb7

# Research analysis on the demo run
cd backend
python -m atos.cli research evaluate <run_id> --bootstrap --resamples 2000
python -m atos.cli research monte-carlo <run_id> --runs 2000
python -m atos.cli research sensitivity <run_id>

# Verification against an independent source
python -m atos.cli research verify <dataset_id> \
    --reference vendor.csv --reference-source "Vendor B" --tolerance 0.05

# Contracts
make check-contracts           # fails if contracts.ts is stale
make contracts                 # regenerate after an API change
```

### Sample output (fixture run — honest numbers)

```
run run.e2b88cd4deb7: 10 closed trades
  net P&L                -1.12284
  profit factor      0.7701
  expectancy         -0.11228 cash
  win rate           0.7
  max closed DD           3.34901
  expectancy_cash  -0.112284 [-0.8215875, 0.47373615] (95%, trade resampling, seed 7)
  profit_factor    0.77012228 [0.20292421, 5.65626493]

sensitivity  x1.0 net=-1.12284 PF=0.7701 | x1.5 net=-3.62284 | x2.0 net=-6.12284
             edge reaches zero at x0.775 costs
```

The expectancy interval spans zero, `shuffle` Monte Carlo reports P(loss) = 1.0
(every reordering of these ten trades loses money), and the edge dies at 0.775×
costs. **This is a fixture exercising the software, not a strategy.**

---

## 9. Migration and backup

One new forward migration, `006_research_campaigns.sql`: campaigns, jobs, trials,
provider downloads and verification evidence. Additive only; nothing existing is
altered.

```bash
cp data/atos.db data/atos.db.bak     # then start the app; migrations run on boot
```

Rollback: restore the backup. `make demo-session` never touches an existing
database.

---

## 10. What is still not verified

1. **No real market feed has ever been loaded.** Every figure remains from the
   labelled fixture. The provider infrastructure is ready; the data is not here.
2. **No signal-level Pine parity.** The reference source is absent (§6.3).
3. **Nothing runs on a schedule.** Jobs execute when submitted via the service
   or API call; there is no daemon. A crash mid-job leaves a `running` row that
   `GET /jobs/resumable` surfaces with its checkpoint.
4. **Campaign jobs run on the request thread.** Fine for one operator and small
   grids; a long optimisation would hold a connection open. Moving to a thread
   changes no contract (submit/cancel/poll).
5. **The tool registry has never been driven by a model.** The schemas are
   OpenAI- and Ollama-shaped and validated, but no LLM has called one.
6. **Optimisation only scores declared parameters.** There is no strategy
   recompilation per trial; the scorer is injected.
7. **Stooq's real response has never been parsed.** The parser is tested against
   a synthetic payload with the documented column order.
8. **A verification run has never touched a real second vendor.** The workflow
   is tested end to end on synthetic frames.

---

## 11. Deliberately not attempted

Live streaming, feed-health kill switch, authentication, autonomous trading,
real-money execution. ADR-008 §8 gates the last; the brief excludes the rest
from this assignment. No broker order path exists anywhere in this branch.
