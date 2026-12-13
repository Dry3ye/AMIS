# Reconciliation: completed milestone vs. upstream governance

**Date:** 2026-12-13
**Branch base:** `6fdee70` (merge of PR #6)
**Purpose:** the M0–M4 handoff listed the ATOS Constitution, ADRs 005–008 and the
AMIS overhaul brief as *not present in the workspace*, so that work was written
against ADR-009, the brief and the code alone. Those documents are now present.
This note records what the review found, what changed as a result, and what is
still open. It is the checkpoint before M5 work starts.

## 1. Documents now available

| Document | Status now |
|---|---|
| `ATOS-Constitution.md` (646 lines, v1.0) | present |
| `Architecture/Constitution-Knowledge-Hub.md` | present |
| `Research/Primary-Objective-ATOS-Constitution.md` | present |
| `Decision Records/ADR-005` … `ADR-008` | present |
| `AMIS_Design_Brief.md` (overhaul brief) | present (session copy) |

Previously only ADR-009 existed in-repo. Every claim below was checked against
the text, not against memory of it.

## 2. Findings

### 2.1 Compliant as built — no change required

| Requirement | Source | Evidence in the code |
|---|---|---|
| Deterministic engine; replay never re-invokes a model | ADR-003, ADR-008 §5 | `run.e2b88cd4deb7` reproduces byte-identically from a fresh clone; replay returns the stored run |
| Append-only, typed, versioned events | ADR-006 | `backend/atos/events/`; no mutation paths |
| SQLite, numbered forward migrations, WAL, FKs, `schema_version` | ADR-007 | `atos/db/connection.py`, `atos/db/migrate.py`, migrations 001–005 |
| No broker credentials in domain/kernel; MT5 read-only | ADR-008 §2, brief | `execution/mt5.py` rejects submissions; enforced in `test_mt5_demo_*` |
| Hard risk controls outside model authority | ADR-008 §3 | `kernel/risk.py` allowlist and notional limits are not parameterised by any strategy |
| Cost-aware evaluation recorded with every run | ADR-005 §3 | `ResearchCosts` is versioned into every manifest |
| All trials logged, not just the best | ADR-005 §4 | run table is append-only; target selection persists each candidate |

### 2.2 Gaps found — addressed in this branch

1. **ADR-005 §1 is not enforced anywhere.** The protocol requires a hypothesis
   note (claim, mechanism, scope, signal, metric, cost model, kill criteria,
   version) *before* data work, and ADR-005 compliance says a strategy without
   one "fails review". The M0–M4 work wrote the models straight into
   `strat/session/config.py`; no hypothesis record exists. → M5.1 adds
   `domain/hypothesis.py` enforcement (see 2.3) and a hypothesis record per
   session model.
2. **ADR-005 §2 `explore`/`confirm` phases and the sealed OOS test** exist only
   as prose. Nothing in the code tags a run with its phase, so a confirm-phase
   run could silently reuse exploration data. → M5.2 adds phase tagging, a
   sealed holdout that refuses to re-simulate, and a trial ledger.
3. **The brief's "After first use" item 2** asks for walk-forward, Monte Carlo
   and cost sensitivity. None existed; `select_targets` was the only
   optimisation, and it re-simulates the training window with no bound on how
   many trials were attempted. → M5.2.
4. **The brief's "After first use" item 1** asks for a provider with resumable
   pulls, deduplication and immutable revisions. Only CSV import existed. → M5.3.
5. **The brief's "After first use" item 3** asks for cancellable background
   jobs with progress and restart recovery. None existed. → M5.4.

### 2.3 Constitution requirements that change how this work is done

- **"No feature may be implemented before documentation exists."** Each M5
  milestone therefore lands its design note before its code.
- **"Every module must have one responsibility"** and the layer order
  `api → services → runtime → kernel → domain`. New research code sits in
  `atos/research/` (pure functions) or `atos/services/` (orchestration) and is
  not imported by `domain/`.
- **"Every algorithm must be testable."** Optimisation, walk-forward and Monte
  Carlo are pure functions over an injected simulator so they can be tested with
  a two-line fake instead of a 4 536-bar fixture.

## 3. Brief items this branch does not attempt

| Item | Why not | Tracked as |
|---|---|---|
| Live paper streaming, feed-health stops, kill switch | brief's "After first use" item 3, second half; requires a live feed | outstanding |
| Autonomous research agent making decisions | ADR-008 §8/§9 gate; needs operator approval and paper evidence | outstanding |
| Authentication / network authorisation | "No external access without authentication" | outstanding |
| Real-money execution | explicitly out of scope in the brief | not started, correctly |
| Signal-level Pine parity | **the Pine source is not in the repository** | blocked, see §4 |

## 4. Outstanding dependency: the Pine reference

The brief says "The companion package includes the original Pine code for exact
threshold reference." The repository contains no `.pine` file and none of the
three model definitions in any other form — only prose in the brief's model
table. Signal-level parity therefore **cannot** be established in this branch.

What was done instead (M5.5): a parity *harness* with the Pine contract encoded
from the brief's prose (warm-up, ATR smoothing, tick rounding, reservation and
cost filter as described), plus a documented list of the specific unknowns that
only the Pine source can settle. The harness is ready; the reference is the
missing input. Declaring parity without it would be a false claim, so none is
made.
