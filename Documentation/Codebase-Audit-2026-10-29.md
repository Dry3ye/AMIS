---
title: "AMIS / ATOS — Principal Engineering Audit & Transformation Blueprint"
date: 2026-10-29
auditor: Principal Staff Engineer (Arena Agent Mode)
scope: repository root @ baf7de5
status: final
related: [ADR-006, ADR-007, Requirements-System-Boundary]
---

# AMIS / ATOS — Master Codebase Review & Elevation Protocol

> **Method note.** Every finding below is grounded in the code at commit `baf7de5`. Nothing here is
> speculative. I read all 4,890 lines of Python, all 276 lines of TSX, the 92 markdown documents,
> the nine shell/batch launchers, executed the full test suite, ran `ruff`, type-checked the frontend,
> and empirically probed the running FastAPI app. Where a claim is empirical, the measurement is quoted.
> Verification log: [Appendix A](#appendix-a--verification-log).

---

## ⚠️ Read this first: what this repository actually is

The single most important framing insight of this audit:

| Artifact | Size | Ratio |
|---|---|---|
| Documentation (`**/*.md`) | 92 files, **9,379 lines** | **1.9×** the code |
| Python application + tests | 37 files, **4,890 lines** | — |
| Frontend TypeScript | 2 files, **284 lines** | — |

This is a **research vault with an application attached**, not a trading platform with docs. That is not
a criticism — the intellectual asset is genuinely strong (see [Strengths](#-strengths--whats-working)).
But it explains the dominant failure mode: **the documented architecture is 1–2 generations ahead of the
implemented architecture**, and the gap is already leaking into the README, the ADRs, and the API surface.

The result is a codebase that is *honest about being early* in its code comments and *dishonest about it*
in its entry points. The plan below closes that gap without throwing away the good parts.

---

# PHASE 2: DIAGNOSTIC REPORT

## Executive Summary

**Grade: 🟠 Significant** (*upper end — a credible v0.1 skeleton wearing a production jacket*).

The deterministic kernel (`kernel/`, `runtime/`, `execution/`, `events/`) is genuinely well-designed:
small pure functions, an injected clock, a hexagonal adapter boundary, and a no-look-ahead fill model that
is actually correct and actually tested. The 82-test suite passes, is fast (< 1 s), and contains real
determinism tests rather than coverage theatre.

Three things block the word "production". **(1) Nothing is persisted end-to-end** — every backtest run from
the API or UI is thrown away, so `/runs`, `/journal`, and the entire WebSocket layer are inert. **(2) The
"deterministic engine" contract is violated at the artifact level** — event IDs and timestamps use
`uuid4()`/`datetime.now()`, so no run can be replayed byte-for-byte, and one test asserts determinism in a way
that can only pass *because* of that non-determinism. **(3) There is zero engineering infrastructure** — no CI,
no lint config, no type checking, no lockfile, no dependency pinning, no auth, and unbounded inputs that let a
single HTTP request freeze the server for ~2.5 minutes (measured).

The good news: the fixes are surgical, not structural. The architecture you *want* is already 70% drawn.
The work is wiring, discipline, and deleting the placeholders.

## Scoreboard

| Dimension | Score | Assessment |
|---|---|---|
| **Architecture & Structure** | **6/10** | Correct target layering (domain → kernel → runtime → adapters); real hexagonal boundary. But API imports the CLI, journal schema bypasses migrations, and a dead event subsystem ships as a feature. |
| **Code Quality & Craftsmanship** | **5/10** | Small, single-purpose functions with docstrings that explain *why*. Undermined by 20 unused imports, a 398-line store with 20 inline `import sqlite3`, and a `__import__("atos.cli", ...)` dependency hack. |
| **Error Handling & Resilience** | **4/10** | Domain errors are typed (`RiskDecision.reason_code` is exemplary). The API turns user error into HTTP 500, placeholders return 200 "not implemented", and 9 broad `except Exception` blocks swallow failures. |
| **Security Posture** | **5/10** | ✅ No secrets committed, parameterised SQL everywhere, local-first by design. ❌ No auth, no input bounds (DoS verified), no rate limiting, no CORS policy, no CSP. |
| **Performance & Scalability** | **4/10** | `EventBus` retains every event forever (**174.6 MB / 200k bars, measured**); backtests run CPU-bound inside `async def` (**150 s event-loop block, measured**); `MAX(seq)` per insert; `migrate()` on every request. |
| **Testing & QA** | **6/10** | 82 tests, 0.98 s, meaningful determinism + no-look-ahead coverage. But one assertion is a **false positive**, tests mutate the repo and the production DB, and there is no coverage measurement. |
| **DevOps & Developer Experience** | **2/10** | No CI, no lint/format/type config, no lockfile, no Docker, no Makefile. Windows-only `.bat` launchers plus two orphan PowerShell scripts for tooling that isn't in this repo. |
| **Documentation** | **7/10** | 7 real ADRs, a 680-line constitution, a coherent glossary, cross-linked research notes. README is materially wrong; no CONTRIBUTING, no API docs beyond FastAPI defaults, no runbook. |
| **Dependencies & Technology** | **4/10** | Good choices on paper (FastAPI, Pydantic 2, SQLite). Five heavy dependencies are never imported; nothing is pinned; `pyproject.toml` declares no dependencies at all. |

**Composite: 4.8 / 10** — *a 7/10 design with a 3/10 operational envelope.*

---

## Critical Findings

Ordered by risk-adjusted impact. Effort/impact tags per the protocol.

### 🔴 C-1 — No run is ever persisted; three shipped features are inert
**Where** `backend/atos/api/routes.py:50-67` (`run_backtest_endpoint`), `backend/atos/runtime/backtest.py:50-69`,
`backend/atos/api/journal_routes.py:86-108`
**What** `BacktestRuntime` accepts `persistence=` and `runs=` but **every call site omits both**:

```python
# routes.py:54-58 — no persistence, no RunRepository
rt = BacktestRuntime(
    bars=bars,
    strategy=StatArbPairs(config),
    strategy_name=request.strategy,
)
```
Consequently `BacktestResponse.run_id = rt.run_id or "ad-hoc"` is *always* `"ad-hoc"`, and nothing is written
to `runs` or `event_log`.
**Measured** After a real `POST /api/v1/backtest` that returned 200 with 12 fills:
`GET /api/v1/runs` → `[]` (0 rows).
**Why it matters** Run History, Trade Journal, and the WebSocket progress feed all key off `run_id`.
The entire Phase 7/10/11 surface is decorative. This is the difference between a demo and a product.
Worse, the UI presents these as working screens.
**Severity** 🔴 Critical 💪 Strategic Investment

---

### 🔴 C-2 — The determinism contract is broken at the artifact layer, and a test hides it
**Where** `backend/atos/events/base.py:17-19`, `backend/atos/domain/intent.py:38`,
`backend/atos/kernel/execution.py:58`, `backend/tests/test_golden.py:97-115`
**What** The kernel takes an injected `Clock` — correct. But events are constructed with the **wall clock and
a random UUID**:

```python
# events/base.py
event_id: str = Field(default_factory=lambda: f"evt.{uuid4().hex[:12]}")
occurred_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
```
```python
# domain/intent.py:38 → kernel/execution.py:58
intent_id: str = field(default_factory=lambda: f"int.{uuid4().hex[:8]}")
plan_id=f"plan.{intent.intent_id}.{index}"
```
So the `Clock` is threaded through the runtime and **never used to stamp anything**. The event log cannot be
replayed to an identical byte stream; `ADR-006`'s "auditability" and `Runtime-Contexts`' "identical
kernel-internal decisions" hold only for *prices and quantities*, not identity or time.

**The damning part** — this false-positive test:

```python
# tests/test_golden.py:102-115
bars1 = synthetic_bars(seed=42, n_flat=180)
bars2 = synthetic_bars(seed=123, n_flat=180)   # seed is IGNORED (synthetic.py:36-37)
...
assert rt1.fills != rt2.fills, "Different seeds produced identical fills"
```
`synthetic.py` explicitly discards the seed (`_ = seed`). I verified the metrics are **identical**
(`total_pnl=101.45` for both). The assertion passes only because `plan_id` embeds a fresh `uuid4()`.
A test named "different seeds produce different fills" passes because of non-determinism.
**Why it matters** This is the single most dangerous kind of bug: it makes the audit trail untrustworthy
*and* makes the test suite lie about it. In a trading system, "deterministic" is the load-bearing wall.
**Severity** 🔴 Critical 🎯 Quick Win (mechanism) / 💪 Strategic Investment (contract)

---

### 🔴 C-3 — Unbounded inputs let one request block the whole server for minutes
**Where** `backend/atos/api/schemas.py:30-34`, `backend/atos/api/routes.py:51`
**What** `BacktestRequest.n_flat: int = 180` has no bounds; the handler is `async def` but performs
CPU-bound work synchronously.
**Measured**

| Request | Result |
|---|---|
| `{"n_flat": -1}` | **200 OK** (nonsense accepted) |
| `{"config": {"nope": 1}}` | **500** (`TypeError` from `PairsConfig(**...)`) |
| `{"n_flat": 2000000}` | **200 OK after ~150 s** — entire process blocked |

**Why it matters** Even on a local-first box, this is a self-DoS and a latent remote DoS the moment the app is
exposed (which `scripts/run_prod.bat` invites: `--host 127.0.0.1` is fine, but there is nothing else in the
way). The event loop is single-threaded; every other request — including the health check — stalls.
**Severity** 🔴 Critical 🎯 Quick Win

---

### 🔴 C-4 — Event bus leaks memory without bound (174 MB per 200k bars, measured)
**Where** `backend/atos/kernel/bus.py:38,44-47`
**What**

```python
self._published: list[DomainEvent] = []
...
self._published.append(event)   # never trimmed, never read except for a count
```
`Runtime._state["events"]` (`runtime/base.py:46,79`) accumulates every bar too.
**Measured** 200,000 published bar events → **174.6 MB retained**, still climbing.
**Why it matters** A `LiveRuntime` running unattended (`scripts/daily-startup.ps1` starts things at 6 a.m.
and walks away) grows until OOM. A 10-year 1-minute backtest is ~3.8 M bars ≈ 3.3 GB.
**Severity** 🔴 Critical 🎯 Quick Win (delete `_published`; replace count with a counter)

---

### 🟠 C-5 — API layer imports the CLI layer; dependencies are resolved with `__import__`
**Where** `backend/atos/api/routes.py:26`, `backend/atos/api/journal_routes.py:22,40,91`
**What**

```python
# routes.py — presentation → presentation coupling, 5 unused imports
from atos.cli import DEFAULT_SETTINGS, run_backtest, run_dataset_list, \
    run_dataset_register, run_run_list, run_run_show
```
```python
# journal_routes.py — dependency injection via dynamic import
def get_journal_store(settings: Settings = Depends(
    lambda: __import__("atos.cli", fromlist=["DEFAULT_SETTINGS"]).DEFAULT_SETTINGS)) -> JournalStore:
```
plus a module-global singleton (`_journal_store`, `_atos_ai`) mutated across requests.
**Why it matters** This is a circular dependency at the layer level (API ⇄ CLI) and it is why `Settings`
cannot be swapped for tests, which is why tests write to the **real** `data/atos.db`.
Additionally `journal_routes.py:111` puts `from typing import Any` **after** the code that uses it.
**Severity** 🟠 High 🎯 Quick Win

---

### 🟠 C-6 — Journal schema bypasses the migration system (violates ADR-007)
**Where** `backend/atos/journal/store.py:85-156`, `backend/atos/ai/rag/index.py:49-66`
**What** Two tables — `journal_entries` (+ FTS5 + triggers) and `documents` — are created by
`CREATE TABLE IF NOT EXISTS` at runtime, in application code, outside `db/migrations/`.
`ADR-007` states verbatim: *"Migration discipline: every schema change = new numbered migration."*
**Why it matters** Schema is now defined in three places with no single source of truth; a future
`ALTER TABLE` cannot be expressed; the FTS index has **only an INSERT trigger** (`store.py:146-153`) with no
UPDATE/DELETE trigger, so it silently desynchronises the moment an edit path is added.
**Severity** 🟠 High 🎯 Quick Win

---

### 🟠 C-7 — Tests mutate the repository and the production database
**Where** `backend/tests/test_api.py:11`, `backend/tests/test_ai.py:68-79`, `backend/atos/config.py:15-23`
**What**
* `TestClient(app)` uses `DEFAULT_SETTINGS.db_path` = `<repo>/data/atos.db`. After my test run, `data/atos.db`
  existed on disk with real rows.
* `test_prompt_library_register_and_get` instantiates `PromptLibrary()` with the default root **inside the
  package** and calls `register()`, which writes `atos/ai/prompts/prompts/library/custom.v2.md`.
  That file is **committed to the repo** and was rewritten (mtime updated) by the test run.
**Why it matters** Non-hermetic tests are flaky, order-dependent, and can corrupt a developer's local state.
`data/*.db` being gitignored hides the damage rather than preventing it.
**Severity** 🟠 High 🎯 Quick Win

---

### 🟠 C-8 — API turns every domain/user error into HTTP 500
**Where** `backend/atos/api/routes.py:77-88`
**What** `DatasetRepository.register` raises `ValueError("Dataset '...' already exists")`
(`db/repository.py:49-50`). The route has no handler.
**Measured** `POST /api/v1/datasets` twice with the same id → `200`, then **`500 Internal Server Error`**.
Correct behaviour is `409 Conflict`.
**Why it matters** Clients cannot distinguish "you made a mistake" from "the server is broken"; the frontend
shows `Failed` with no reason.
**Severity** 🟠 High 🎯 Quick Win

---

### 🟠 C-9 — WebSocket subsystem is dead code shipped as a feature
**Where** `backend/atos/api/routes.py:110-172`
**What** `ConnectionManager.broadcast()` (line 149) has **zero call sites** (`grep` confirmed).
The endpoint accepts connections, then loops on `receive_text()` and discards input. No ping/pong, no
auth, no run binding, no backpressure. `Frontend/Settings` advertises
`ws://localhost:8000/api/v1/ws/{run_id}` as if it streams.
**Severity** 🟠 High 🧹 Housekeeping (delete) or 🎯 Quick Win (implement 40-line real version)

---

### 🟡 C-10 — Risk accounting mixes units (quantity vs USD)
**Where** `backend/atos/runtime/base.py:52-63`, `backend/atos/kernel/execution.py:32-34`
**What**

```python
@staticmethod
def _notional(intent: Intent) -> float:
    return float(intent.metadata.get("notional_usd", 1.0))   # dollars, from a magic dict key

def _on_order_filled(self, event):
    self.risk.settle(event.payload["intent_id"], event.payload["quantity"])  # units!
```
and

```python
@property
def requested_notional_usd(self) -> float:
    return self.quantity        # name says USD, value is units
```
It "works" only because `qty_rule="fixed_100"` and `notional_usd=100.0` coincide numerically.
Change `qty_rule` to `risk_1pct` (qty `0.01`) and exposure accounting silently collapses to ~0.
**Why it matters** This is the risk gate — the one component that must never be approximately right.
**Severity** 🟡 Medium (latent High) 💪 Strategic Investment — see also *primitive obsession* below.

---

### 🟡 C-11 — `EventStore.append` derives ordering with `MAX(seq)` per insert
**Where** `backend/atos/db/event_store.py:27-46`
**What**
```sql
VALUES (?, ?, ?, ?, ?, ?,
        COALESCE((SELECT MAX(seq) FROM event_log), 0) + 1, ?)
```
O(n) per append, non-monotonic under concurrency, and there is **no UNIQUE constraint on `seq`**, so two
writers can produce duplicate ordering — the exact failure that destroys an audit log.
**Severity** 🟡 Medium 🎯 Quick Win

---

### 🟡 C-12 — Connection hygiene contradicts the ADR
**Where** `backend/atos/db/migrate.py:14-16` vs `backend/atos/db/event_store.py:18-21`,
`backend/atos/db/repository.py:27-30`
**What** `PRAGMA foreign_keys = ON` and `journal_mode = WAL` are executed **only inside `migrate()`**.
Every business read/write opens a fresh connection with neither, and no `timeout`. FK constraints declared in
`002_datasets_runs.sql:21` (`dataset_id REFERENCES datasets(dataset_id)`) are therefore **not enforced**.
No connection is pooled; every API call opens a new handle.
**Severity** 🟡 Medium 🎯 Quick Win

---

### 🟡 C-13 — Dead code, dead config, and orphans
Verified by inspection + `ruff`:

| Item | Location | Note |
|---|---|---|
| 20 unused imports | `routes.py`, `journal_routes.py`, `journal/store.py`, `kernel/bus.py`, `domain/instrument.py` | `ruff F401`, all auto-fixable |
| `load_fixture` / `save_fixture` never called; path is broken | `tests/golden/fixtures.py:12` → `tests/golden/golden/` | dead + wrong |
| No-op `if not entries and ... : pass` | `journal_routes.py:51-54` | dead branch |
| Placeholder endpoint returning 200 | `journal_routes.py:86-108` | advertised feature is a stub |
| `DEFAULT_SETTINGS` dataclass hack | `config.py:16-23` (`field(default=None)` + `# type: ignore` + `object.__setattr__`) | should be `Path \| None = None` |
| Orphan scripts | `scripts/daily-startup.ps1`, `scripts/register-startup-task.ps1` | start **OmniRoute** and **Hermes** — unrelated to ATOS; hardcoded `C:\Users\User\Documents\dev\AMIS` |
| Unused frontend dep | `react-router-dom` is used; `package-lock.json` (1,834 lines) pins it — fine | ✅ |
| Unused Python deps | `sqlalchemy`, `pandas`, `numpy`, `statsmodels`, `pydantic-settings` | **never imported in app code** |

**Severity** 🟡 Medium 🧹 Housekeeping (large payoff: fastest readable diff in the repo)

---

### 🟡 C-14 — The README describes a repository that does not exist
**Where** `README.md:9-17, 27, 51`
```text
│   ├── engine/   # Deterministic trading engine      ← actual: kernel/ runtime/ execution/
│   ├── data/     # Market data ingestion             ← does not exist
│   └── strategies/ # Strategy families               ← actual: strat/statarb/pairs/
├── frontend/atos-frontend/                           ← actual: frontend/
```
It also claims **SQLAlchemy** (code is raw `sqlite3`), **NumPy/Pandas/Statsmodels** (never imported), and
`cd frontend/atos-frontend` (path does not exist).
**Why it matters** The README is the only onboarding artifact; a new engineer's first 20 minutes are spent
discovering it is wrong. That is expensive trust.
**Severity** 🟡 Medium 🎯 Quick Win

---

## 🟢 Strengths — what's working (preserve these)

1. **The no-look-ahead fill model is correct and proven.**
   `Runtime.step()` (`runtime/base.py:70-99`) fills *pending* orders against the current bar **before** the
   strategy sees it, and `test_market_order_fills_on_next_bar_no_lookahead` asserts it. This is the #1 mistake
   in hobby backtesters and it is nailed down here.

2. **The hexagonal boundary is real, not aspirational.**
   `ExecutionAdapter` (`execution/adapter.py`) has exactly three abstract methods; `SimulatedExchange` and
   `Mt5Adapter` share it; no kernel module imports `MetaTrader5`. The core is testable without a venue.

3. **Pure, deterministic signal functions.**
   `signals/spread.py`, `signals/cointegration.py`, `signals/entry_exit.py` are dependency-free, side-effect-free,
   and individually trivially testable. `estimate_beta` even guards `den == 0.0`. This is the shape the rest of
   the code should grow into.

4. **Typed domain rejections.**
   `RiskDecision.admitted / reason_code / rejected` (`kernel/risk.py:20-31`) is better error design than most
   production systems: no exceptions for control flow, machine-readable reasons for the audit log.

5. **Immutable domain entities with versioned transitions.**
   `Hypothesis.advance()` and `Instrument.transition()` return *new* versions and record `previous_status`.
   That is event-sourcing discipline applied at the entity level — exactly right for ADR-006.

6. **SQL hygiene.** Every single query is parameterised. Zero string interpolation of user data into SQL.
   Zero secrets in the tree (`.gitignore` covers `.env`, `data/*.db`). For a trading app, that is a genuinely
   good starting posture.

7. **The vault.** 7 ADRs that state context/decision/consequences (the SQLite ADR is a model of the form),
   a constitution, a glossary, and research notes cross-linked with `[[wikilinks]]` for Obsidian. The thinking
   is ahead of the code, and that's a much better problem than the reverse.

8. **Tests are fast and diagnostic.** 82 tests in 0.98 s. `tests/test_runtime.py` builds tiny synthetic bars
   and asserts specific numeric outcomes — tests that fail *informatively*.

---

# PHASE 1: RECONNAISSANCE (evidence walked down the required dimensions)

## 1.1 Architecture & Structure

**Pattern:** layered modular monolith with a hexagonal core and event-sourced persistence.

```text
            ┌───────────────────────────────────────────────┐
  delivery  │  cli.py            api/routes.py  api/journal_routes.py   frontend/App.tsx
            └───────┬───────────────────┬───────────────┬───────────┘
                    │  (imports ▲ the wrong direction — C-5) │
            ┌───────▼───────────────────▼───────────────────▼───────────┐
  runtime   │  runtime/base.py  backtest.py  replay.py  live.py          │
            └───────┬──────────────────────────────────────────────────┘
            ┌───────▼──────────────────────────────────────────────────┐
  kernel    │  bus.py   risk.py   execution.py   time.py                 │  ← pure, deterministic
            └───────┬──────────────────────────────────────────────────┘
            ┌───────▼────────────┐   ┌──────────────────────────────────┐
  ports     │ execution/adapter  │   │ db/*  journal/store  ai/*        │  ← I/O boundary
            └────────────────────┘   └──────────────────────────────────┘
            ┌──────────────────────────────────────────────────────────┐
  domain    │ intent.py  hypothesis.py  instrument.py  events/*         │  ← no I/O, no deps
            └──────────────────────────────────────────────────────────┘
```

* ✅ **Separation of concerns is real** in `domain/`, `kernel/`, `execution/`.
* ✅ **No import cycles** in the kernel — verified by tracing every `from atos.*` edge.
* ❌ **One layer inversion:** `api/ → cli/` (C-5). The API imports five CLI functions it never calls.
* ❌ **Two persistence dialects:** `db/repository.py` (dict row factory) vs `journal/store.py` (its own
  connection, its own schema, its own JSON decoding repeated 5×) vs `ai/rag/index.py` (a third).
* ⚠️ **The "spine"** is `Runtime.step()` → `StrategyHook` → `RiskGate` → `ExecutionPlanner` → `ExecutionAdapter`
  → `EventBus`. It is clean, 30 lines, and it is the part worth protecting.
* ❌ **Cross-cutting concerns are absent, not centralised.** No logging anywhere in `atos/` (only `print` in
  `cli.py`), no request IDs, no central exception handler, no auth middleware, no validation layer beyond
  Pydantic on 2 of 9 endpoints.

## 1.2 Code Quality & Craftsmanship

* **Naming:** mostly excellent and self-documenting — `_maybe_fill`, `pair_fills`, `build_run_entry_from_metrics`,
  `in_position_action`. Occasional jargon leaks: `_spread_z`, `z_kill`, `qty_rule`.
  One misnomer that matters: `ExecutionPlan.requested_notional_usd` returns quantity (C-10).
* **SRP:** good in `kernel/`, `signals/`, `research/metrics.py` (every function < 30 lines).
  Bad in `journal/store.py` (398 lines, 5 near-identical row-mapping loops, 20 inline imports) and
  `api/routes.py` (routing + orchestration + WebSocket infra in one file).
* **DRY violations (verified):**
  * JSON column decode repeated 5× — `journal/store.py:243-248, 266-271, 307-312, 330-335` (identical loops).
  * `import sqlite3` / `import json` inside **every** `JournalStore` method (20 occurrences).
  * `get_test_tmp` + `cleanup_test_tmp` duplicated in `tests/test_ai.py:26-40` and `tests/test_journal.py:24-38`.
  * `_connect` defined twice (`db/event_store.py:18`, `db/repository.py:27`) with different row factories.
  * Two `health` endpoints (`main.py:20` and `routes.py:23`) returning the same payload on different paths.
* **Code smells present:** primitive obsession (`metadata={"notional_usd": ...}` as an untyped side-channel),
  shotgun surgery (adding a DB column requires touching model + 5 mapping loops + schema + DTO), message-chain
  in `journal_routes`, and a god-module in `routes.py`.
* **Readability:** a new engineer can read `domain/` and `kernel/` cold. They cannot read `journal_routes.py`.

## 1.3 Error Handling & Resilience

| Pattern | Count | Verdict |
|---|---|---|
| `except Exception:` swallowing | 9 | ❌ `lmstudio/client.py:141,192,226,256,290`; `prompts/library.py:47` (`pass  # skip invalid files`); `routes.py:156` |
| Empty/`pass` handlers | 2 | ❌ `library.py:47`, `journal_routes.py:51-54` |
| Unhandled domain error → 500 | 1 class | ❌ C-8 (verified 200→500) |
| Typed domain rejection | ✅ | `RiskDecision` — exemplary |
| Re-raise with lifecycle update | ✅ | `backtest.py:62-65` marks run `failed` then re-raises |
| Retry / circuit breaker / timeout | ❌ | none anywhere except HTTP client timeout |
| Graceful degradation | ⚠️ | Journal falls back FTS→LIKE (good), then masks *all* `OperationalError`s (risky) |

**Edge cases unaccounted for:** duplicate dataset id (500), unknown config key (500), negative `n_flat` (200),
`n_flat` unbounded (DoS), strategy name not validated against the registry (`request.strategy` is echoed
back and stored, never checked), nonexistent `qty_rule` raises `ValueError` → 500 inside the runtime.

## 1.4 Security Posture

| Check | Result |
|---|---|
| Hardcoded secrets / keys / tokens | ✅ **None.** `.gitignore` covers `.env`, `data/*.db` |
| SQL injection | ✅ All parameterised; `%{query}%` in `store.py:294` is a *bound parameter*, safe |
| XSS | ⚠️ React escapes by default; no `dangerouslySetInnerHTML` — acceptable |
| CSRF | N/A (no cookie auth) — but also **no auth at all** |
| Authentication / authorisation | ❌ **Absent on every endpoint**, including `POST /backtest` and the MT5 path |
| Input validation | ❌ Partial: 2 endpoints validated, config dict passed raw to a dataclass constructor |
| Rate limiting / abuse protection | ❌ None |
| CORS policy | ❌ None configured (dev works only via Vite proxy) |
| Security headers / CSP | ❌ None |
| Dependency CVEs | ⚠️ **Unassessable** — no pins, no lockfile, no scanner. `>=` floor means a ``pip install`` today may differ from tomorrow |
| Encryption at rest / in transit | ⚠️ None (by ADR-007 design for local-first) — must be documented as a *boundary*, not an omission |
| Sensitive data in logs | ✅ No logging exists to leak into (temporarily a benefit) |
| `Mt5Adapter.connect(login, server)` | ⚠️ Sets `_connected = True` with **no credential verification**; `submit` still rejects, so no live risk, but the flag lies |

**Assessment:** the threat model is "single-user localhost", which is legitimate — but it is *implicit*.
Nothing in the code or docs enforces it. Bind to `127.0.0.1` in `run_prod.bat` is the only control.

## 1.5 Performance & Scalability

Measured, not guessed:

| Finding | Measurement |
|---|---|
| `EventBus._published` unbounded | **174.6 MB** retained after 200k bars |
| CPU-bound work in `async def` | **~150 s** full-process stall for `n_flat=2_000_000` |
| `synthetic_bars(n_flat=200_000)` | **2.4 s** pure CPU, single-threaded, on the event loop |
| `migrate()` per API request | 0.20 ms each, plus a new file handle + 3 PRAGMAs per call |
| `EventStore.append` | O(n) `MAX(seq)` subquery per event, no unique index |
| Connections | none pooled, none reused, no `timeout` → `database is locked` under concurrency |
| Caching | none (nor needed yet) — but `list_strategies()` hardcodes the registry it should read from disk |

**At 10× load:** the API serialises all backtests on one thread and one SQLite writer. At 100×: catastrophic.
The honest note in ADR-007 ("Not suitable for multi-instance HFT-scale writes") is correct — but the code
doesn't even meet the single-instance bar because of C-3 and C-4.

## 1.6 Testing & Quality Assurance

* **82 tests / 0.98 s / 0 failures.** Genuinely good starting velocity.
* Layering: unit (`test_domain`, `test_events`, `test_statarb_pairs`), integration (`test_db`, `test_api`,
  `test_runtime`), golden (`test_golden`), AI (`test_ai`), journal (`test_journal`).
* **Failure-path tests exist:** `test_pair_fills_drops_unclosed_leg`, `test_get_nonexistent_run` (404),
  `test_migration_is_idempotent`, no-look-ahead. Better than most v0.1 repos.
* **Problems:** (a) false-positive determinism test (C-2); (b) non-hermetic — writes to repo + prod DB (C-7);
  (c) no coverage tooling at all — coverage % is unknown and unmeasured; (d) no test for *any* HTTP error path
  (500s are untested because they're considered impossible); (e) frontend has **zero** tests;
  (f) `test_golden.py` asserts `metrics1`/`metrics2` computed but never used (`F841`) — leftovers of the
  broken assertion.

## 1.7 DevOps & Developer Experience

* ❌ No `.github/` — **no CI whatsoever**. Nothing prevents a broken commit.
* ❌ No `ruff`/`black`/`mypy`/`eslint`/`prettier` config. `ruff check` on the tree: **49 findings** (20 unused
  imports, 4 `B008`, 3 `B905`, 2 `F841`, 2 `B007`).
* ❌ No lockfile for Python; `package-lock.json` exists for npm ✅.
* ❌ No Dockerfile / compose / Makefile.
* ⚠️ Setup is Windows-only `.bat` (`setup.bat`, `run_prod.bat`) plus two **orphan** PowerShell scripts for
  OmniRoute/Hermes with a hardcoded `C:\Users\User\Documents\dev\AMIS` path.
* ❌ No `.env` / `.env.example` / env var support in `Settings` despite `pydantic-settings` being installed.
* ❌ No `[project.scripts]` entry point, so `prog="atos"` in `cli.py:83` is a lie — you must use `-m atos.cli`.
* ✅ Frontend `tsc --noEmit` **passes** under `strict: true` — real, if shallow, type safety.
* **Onboarding verdict:** a competent engineer needs 1–2 days to get to a running app on Linux, largely because
  the README lies and there is no lockfile.

## 1.8 Documentation & Institutional Knowledge

* ✅ Strong: 7 ADRs, `ATOS-Constitution.md` (680 lines), glossary with defined terms, `Engine-Research/`,
  `Research/Quant-Process/` (walk-forward, overfitting, regime) — this is a genuine competitive asset.
* ✅ `backend/atos/strat/statarb/pairs/docs/module.md` + `manifest.yaml` — a real strategy contract.
* ❌ Root `README.md` is materially incorrect (C-14).
* ❌ No `CONTRIBUTING.md`, no `ARCHITECTURE.md` at root, no API documentation beyond `/docs` auto-generation
  (no tags, no examples, no descriptions on most endpoints), no runbook, no `CHANGELOG`.
* ❌ ADRs are not linked from the README tree; `Documentation/_README.md` (45 lines) is a stub.
* ⚠️ Doc/code drift is systemic: ADR-007's WAL+FK guarantee holds only inside `migrate()` (C-12); ADR-006's
  determinism is not delivered (C-2); `manifest.yaml` duplicates `PairsConfig` defaults with no test tying them.

## 1.9 Dependency & Technology Assessment

| Dependency | Actually used? | Verdict |
|---|---|---|
| `fastapi`, `uvicorn`, `pydantic` 2 | ✅ heavily | Excellent fit |
| `httpx` | ✅ `lmstudio/client.py`; test client | ✅ correct |
| `pytest` | ✅ | ✅ |
| `pyyaml` | ⚠️ **tests only** (`tests/golden/fixtures.py`) | belongs in `[dev]` extra |
| `sqlalchemy` | ❌ **never imported** | remove (~15 MB + transitive) |
| `numpy`, `pandas`, `statsmodels` | ❌ **never imported** | remove until ingestion exists (~200 MB) |
| `pydantic-settings` | ❌ never imported | either use it or remove |
| `MetaTrader5` | optional import, not in requirements | ✅ correctly lazy |

**Versions:** all floors (`>=`), no ceilings, **no lockfile**, and `pyproject.toml` declares **no dependencies**
at all — so `pip install -e backend` (which `setup.bat` runs) installs the package *without* its requirements.
Python floor `>=3.11` is unpinned in practice (no `.python-version`, no matrix).

**Fit for purpose:** FastAPI + SQLite + a pure Python kernel is *exactly right* for a single-user research
platform. The mismatch is not the stack — it's that `statsmodels` was chosen for cointegration (`ADF`, `Johansen`)
and then **not used**: `signals/cointegration.py` does a hand-rolled OLS and never tests for cointegration at
all. The library and the algorithm disagree, and the *name* of the module promises the library.

---

# PHASE 3: TRANSFORMATION BLUEPRINT

**Sequencing contract:** every phase leaves `pytest` green and the app bootable. No phase depends on a later one.

## 🔴 PHASE A — CRITICAL STABILIZATION (Days 1–3)
*Goal: the system stops lying and stops falling over.*

| # | Action | Files | Priority |
|---|---|---|---|
| A1 | Persist backtests: pass `persistence=EventStore(db)` + `runs=RunRepository(db)`; return the real `run_id` | `api/routes.py`, `cli.py` | 🎯 |
| A2 | Bound inputs (`n_flat: int = Field(180, ge=10, le=50_000)`), validate `config` into `PairsConfig` and map `TypeError → 422` | `api/schemas.py`, `api/routes.py` | 🎯 |
| A3 | Move backtest execution off the event loop: `def` (sync) endpoint → FastAPI threadpool, then a `BackgroundTasks`/job model | `api/routes.py` | 🎯 |
| A4 | Central exception handlers: `ValueError → 409/422`, domain errors → typed `ProblemDetail` | `main.py` (new `api/errors.py`) | 🎯 |
| A5 | Delete `EventBus._published` and `Runtime._state["events"]`; keep an int counter | `kernel/bus.py`, `runtime/base.py` | 🎯 |
| A6 | Make tests hermetic: `tmp_path` DB everywhere, `PromptLibrary(root=tmp_path)`; delete committed `custom.v2.md` | `tests/*`, `conftest.py` | 🎯 |
| A7 | Remove or implement the WebSocket; remove the 200-"not implemented" journal endpoint | `api/*` | 🧹 |
| A8 | Inject the clock into event creation (`EventFactory` or pass `occurred_at`), replace `uuid4` with a deterministic `seq`-derived id inside a run | `events/base.py`, `runtime/base.py` | 💪 |

**Exit criteria:** `POST /backtest` returns a `run_id` that appears in `GET /runs`; a 2 M-bar request returns
`422` in < 10 ms; duplicate dataset returns `409`; `pytest` passes with no file written outside `tmp_path`.

## 🟠 PHASE B — FOUNDATION & INFRASTRUCTURE (Week 1)
*Goal: quality becomes automatic instead of aspirational.*

| # | Action | Priority |
|---|---|---|
| B1 | `pyproject.toml`: `[project.dependencies]` (runtime only), `[project.optional-dependencies].dev`, `[project.scripts] atos = "atos.cli:main"`, `requires-python = ">=3.11,<3.13"` | 🎯 |
| B2 | Lock: `uv lock` (or `pip-compile`) → `requirements.txt` becomes generated output | 🎯 |
| B3 | `ruff` config in `pyproject.toml` (`E,F,I,B,UP,SIM,ASYNC`, line-length 100) + `ruff format`; fix all 49 findings | 🎯 |
| B4 | `mypy --strict` on `atos/domain`, `atos/kernel`, `atos/events` first (add per-module `[[tool.mypy.overrides]]` to ratchet) | 💪 |
| B5 | `.github/workflows/ci.yml`: matrix 3.11/3.12 → `ruff check`, `ruff format --check`, `mypy`, `pytest --cov` with fail-under | 🎯 |
| B6 | `.pre-commit-config.yaml`: ruff, ruff-format, mypy, trailing-whitespace, end-of-file | 🎯 |
| B7 | `Settings` from env via `pydantic-settings` (`ATOS_DB_PATH`, `ATOS_DATA_DIR`, `ATOS_LM_BASE_URL`) + `.env.example`; a `get_settings()` with `@lru_cache` | 🎯 |
| B8 | One `db/connection.py`: `connect(path)` with `timeout=5`, `PRAGMA foreign_keys=ON`, `journal_mode=WAL`, `busy_timeout`; all repositories use it | 🎯 |
| B9 | Structured logging (`structlog` or stdlib JSON), request IDs, `logging` replaces `print` in `cli.py` | 💪 |
| B10 | `GET /api/v1/health` returns db/migration/LM-Studio readiness; delete the duplicate `/api/health` | 🎯 |
| B11 | `docker-compose.yml` + `Makefile` (`make dev test lint typecheck build`) for a Linux path | 💪 |

**Exit criteria:** CI runs on every push; a fresh Linux clone reaches a green `make test` in < 5 min from the README alone.

## 🟡 PHASE C — ARCHITECTURAL REFINEMENT (Weeks 2–3)
*Goal: the API becomes a thin delivery mechanism over a service layer.*

| # | Action | Priority |
|---|---|---|
| C1 | Introduce `atos/services/` (`BacktestService`, `DatasetService`, `JournalService`). Routes validate → call service → map DTO. **Remove `api → cli` imports** (C-5) | 💪 |
| C2 | Replace `__import__` Dependencies with `@lru_cache def get_settings()` + `get_run_repository(settings=Depends(get_settings))`; delete module-global singletons | 🎯 |
| C3 | Move `journal_entries`, FTS5, triggers, `documents` into `db/migrations/003_journal.sql`, `004_rag.sql`; add UPDATE/DELETE FTS triggers | 🎯 |
| C4 | Single row-mapping helper `_decode_json_columns(row, *cols)`; kill the 5 duplicated loops; hoist the 20 inline imports | 🎯 |
| C5 | One `SqliteRepository` base class (connect/row-factory/transaction) shared by `db/*`, `journal/*`, `ai/rag/*` | 💪 |
| C6 | Make `notional` a first-class domain concept: `Intent.qty_rule` + `Intent.notional_usd: float` field, not `metadata[...]`; fix `requested_notional_usd` (C-10) | 💪 |
| C7 | `EventStore.append`: `seq` = `AUTOINCREMENT id` or `UNIQUE(seq)` + `INSERT ... SELECT COALESCE(MAX(seq),0)+1` inside `BEGIN IMMEDIATE` | 🎯 |
| C8 | `migrate()` once at app startup (`lifespan`), not per request; wrap each script in a transaction and record the version in the same transaction | 🎯 |
| C9 | Split `routes.py` → `api/routers/{backtests,datasets,runs,journal,ws}.py`; move `ConnectionManager` to `api/ws.py` | 🧹 |
| C10 | Frontend: extract `api/client.ts` (typed, single `request()` with error handling), `components/*`, `pages/*`; kill `any` | 💪 |

## 🔵 PHASE D — CODE QUALITY ELEVATION (Weeks 3–4)

| # | Action | Priority |
|---|---|---|
| D1 | `journal/store.py`: 398 → ~180 lines via C4/C5; `search()` returns a real `total` | 🎯 |
| D2 | Rename for truth: `requested_notional_usd` → `notional_usd` (and make it true); `Mt5Adapter.connect` → `configure()` | 🧹 |
| D3 | Delete dead code: 20 unused imports, `fixtures.load/save_fixture`, no-op branch, orphan PS1 scripts (move to a `ops/` note or delete — they do not belong to ATOS) | 🎯 |
| D4 | Replace `_ = seed` with either real seeded noise (`random.Random(seed)`) **or** remove `seed` from the API contract entirely. Do not ship a parameter that does nothing | 🎯 |
| D5 | `config.py`: `data_dir: Path \| None = None` + `field(default_factory=...)`; drop `object.__setattr__` and both `# type: ignore` | 🎯 |
| D6 | Docstrings for the *hard* logic only: the fill model, `pair_fills` sizing semantics, `settle()` units, the z-score window | 🧹 |
| D7 | `cointegration.py`: either implement a real ADF/Johansen gate (statsmodels) or rename the module to `hedge_ratio.py` — the current name promises a test it never performs | 💪 |

## 🟣 PHASE E — TEST SUITE CONSTRUCTION (Weeks 4–6)

| # | Action | Priority |
|---|---|---|
| E1 | **Fix the false positive** (C-2): delete `test_golden_config_variations` or make `seed` meaningful | 🎯 |
| E2 | Determinism test on the *event stream*, not just fills: run twice with a `FixedClock` + deterministic ids, assert `replay()` equality | 💪 |
| E3 | HTTP error-path tests: 409 duplicate, 422 bad config, 422 out-of-bounds, 404 journal, 200 health — the 500s I found are untested because they were assumed impossible | 🎯 |
| E4 | `conftest.py` fixtures: `tmp_db`, `client` with dependency override, `fixed_settings`; delete duplicated `get_test_tmp` helpers | 🎯 |
| E5 | `pytest-cov`: `fail_under = 80` for `atos/kernel`, `atos/domain`, `atos/research`; report-only elsewhere initially | 💪 |
| E6 | Property tests (`hypothesis`) for `RiskGate` invariants (exposure never negative, never exceeds limit) and `pair_fills` (PnL sign symmetry) | 💪 |
| E7 | Frontend: Vitest + React Testing Library; test the API client error path and one page render | 💪 |
| E8 | Frontend build check in CI (`npm run build`) — it currently passes; keep it that way | 🎯 |

## 🟢 PHASE F — PERFORMANCE & OPTIMIZATION (Weeks 6–7)

| # | Action | Priority |
|---|---|---|
| F1 | Bound the bus (done in A5); add a `max_queue_depth` guard that raises on runaway producers | 🎯 |
| F2 | Stream bars via generator instead of `list[DomainEvent]` — `synthetic_bars` should yield; kills the 2.4 s / 400k-event allocation spike | 💪 |
| F3 | SQLite: `UNIQUE(seq)`, `PRAGMA synchronous=NORMAL` under WAL, connection reuse per request | 🎯 |
| F4 | Real market-data ingestion (`data/` module is documented but absent) with Parquet + dataset checksum verification — today `checksum` is accepted and never verified | 💪 |
| F5 | Load test `/backtest` (`locust` or `hey`): p95 < 2 s at 5 concurrent, no 500s, no event-loop stalls | 💪 |
| F6 | Measure before/after on a 500k-bar backtest; publish the number in the README | 🧹 |

## ⚪ PHASE G — DOCUMENTATION & DX (Week 8)

| # | Action | Priority |
|---|---|---|
| G1 | **Rewrite the README** to match the tree (C-14); add a "Status: v0.1 — what works / what doesn't" table | 🎯 |
| G2 | `CONTRIBUTING.md`: branch model, commit style, `make` targets, the "never break the kernel purity" rule | 🎯 |
| G3 | `docs/ARCHITECTURE.md`: the ASCII diagram from §1.1, module responsibilities, data flow | 🎯 |
| G4 | FastAPI `tags`, `summary`, `response_model_exclude_none`, examples; expose `/docs` intentionally | 💪 |
| G5 | ADR-008 (env config + secrets), ADR-009 (service layer), ADR-010 (deterministic identity), ADR-011 (job execution model) | 💪 |
| G6 | Runbook: how to reset the DB, how to replay a run, how to add a strategy family, what to do when SQLite is locked | 💪 |
| G7 | `Documentation/_README.md` → real index of the vault with MOC links | 🧹 |

## 🏆 PHASE H — PRODUCTION HARDENING (Ongoing)

| # | Action | Priority |
|---|---|---|
| H1 | Auth: bearer token or loopback-only bind enforced in code (`uvicorn --host 127.0.0.1` + startup assertion) | 💪 |
| H2 | Rate limit `/backtest` and `/journal/generate` (`slowapi` or a simple token bucket) | 🎯 |
| H3 | Graceful shutdown: `lifespan` closes the HTTP client, drains the bus, checkpoints SQLite | 🎯 |
| H4 | Watchdog for `LiveRuntime`: heartbeat file + health endpoint + kill criteria (the `z_kill` logic exists, the *runtime* kill switch does not) | 💪 |
| H5 | MT5 adapter: real `submit` with idempotency key, retry with backoff, `VenueError` mapping, and a **demo-account integration test gated by env var** | 💪 |
| H6 | Dependabot/Renovate on both ecosystems | 🎯 |
| H7 | Fail-injection tests: adapter Unreachable, DB locked, LM Studio down → assert graceful degradation, not 500 | 💪 |
| H8 | Backups: `VACUUM INTO` snapshot task + restore test (there is no backup story for the audit log today) | 💪 |

---

# PHASE 4: SPECIFIC IMPLEMENTATION GUIDANCE

### 4.1 Persist the run (A1) — the highest-value 12-line change in the repo

**Before** (`api/routes.py:50-67`)
```python
@router.post("/backtest", response_model=BacktestResponse)
async def run_backtest_endpoint(request: BacktestRequest) -> BacktestResponse:
    bars = synthetic_bars(seed=request.seed, n_flat=request.n_flat)
    config = PairsConfig(**(request.config or {}))
    rt = BacktestRuntime(bars=bars, strategy=StatArbPairs(config), strategy_name=request.strategy)
    rt.run()
    return BacktestResponse(run_id=rt.run_id or "ad-hoc", ...)
```

**After**
```python
@router.post("/backtest", response_model=BacktestResponse, status_code=202)
def run_backtest_endpoint(                                  # sync: FastAPI runs it in a threadpool
    request: BacktestRequest,
    settings: Settings = Depends(get_settings),
) -> BacktestResponse:
    config = build_pairs_config(request.config)              # raises ConfigError -> 422 via handler
    service = BacktestService(settings)                      # owns EventStore + RunRepository
    result = service.run(strategy=request.strategy, config=config, bars=synthetic_bars(
        seed=request.seed, n_flat=request.n_flat,
    ))
    return BacktestResponse(run_id=result.run_id, ...)       # never "ad-hoc"
```

**Validation**
```bash
curl -s -XPOST localhost:8000/api/v1/backtest -d '{"n_flat":180}' -H 'content-type: application/json' \
  | jq -r .run_id                       # run.xxxxxxxxxxxx
curl -s localhost:8000/api/v1/runs | jq 'length'   # >= 1
```

### 4.2 Bound the input (A2/A3)

**Before** `api/schemas.py:30-34`
```python
class BacktestRequest(BaseModel):
    strategy: str = "strat.statarb.pairs"
    seed: int = 42
    n_flat: int = 180
    config: Optional[dict[str, Any]] = None
```
**After**
```python
class BacktestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    strategy: Literal["strat.statarb.pairs"] = "strat.statarb.pairs"
    seed: int = Field(42, ge=0)
    n_flat: int = Field(180, ge=10, le=50_000)
    config: PairsConfigInput | None = None      # typed, not dict[str, Any]
```
`extra="forbid"` + a typed config converts today's three verified 500s into 422s **with a message**.

### 4.3 Delete the memory leak (A5)

**Before** `kernel/bus.py`
```python
self._published: list[DomainEvent] = []
def publish(self, event):
    self._seq += 1
    heapq.heappush(self._queue, Envelope(self._seq, event))
    self._published.append(event)          # retained forever

@property
def processed_count(self) -> int:
    return self._published.__len__() - len(self._queue)
```
**After**
```python
self._processed: int = 0
def publish(self, event):
    self._seq += 1
    heapq.heappush(self._queue, Envelope(self._seq, event))

def drain(self):
    while self._queue:
        envelope = heapq.heappop(self._queue)
        self._processed += 1
        ...
```
**Validation:** the 200k-bar script from Appendix A must report < 5 MB retained.

### 4.4 Deterministic identity (A8 / C-2)

**Before**
```python
event_id: str = Field(default_factory=lambda: f"evt.{uuid4().hex[:12]}")
occurred_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
```
**After**
```python
class EventFactory:
    """Stamp identity and time from the run, never the wall clock."""
    def __init__(self, clock: Clock, run_id: str) -> None:
        self._clock, self._run_id, self._n = clock, run_id, 0

    def stamp(self, event: DomainEvent) -> DomainEvent:
        self._n += 1
        return event.model_copy(update={
            "event_id": f"evt.{self._run_id}.{self._n:08d}",
            "occurred_at": self._clock.utcnow(),
        })
```
Inject into `Runtime`; call before every `bus.publish`. Then the real test becomes possible:

```python
def test_replay_is_byte_identical(tmp_db):
    a = run_fixture(FixedClock(BASE_T), run_id="run.det.1")
    b = run_fixture(FixedClock(BASE_T), run_id="run.det.1")
    assert [e.model_dump() for e in a.replay()] == [e.model_dump() for e in b.replay()]
```

### 4.5 Hermetic tests (A6)

**Before** `tests/test_api.py:11`
```python
client = TestClient(app)          # uses <repo>/data/atos.db
```
**After** `tests/conftest.py`
```python
@pytest.fixture
def client(tmp_path):
    settings = Settings(data_dir=tmp_path, db_path=tmp_path / "test.db")
    migrate(settings.db_path)
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
```

### 4.6 Dependency manifest (B1/B2)

**Before** `pyproject.toml` — no dependencies; `requirements.txt` with unpinned floors.
**After**
```toml
[project]
requires-python = ">=3.11,<3.13"
dependencies = [
  "fastapi>=0.115,<1", "uvicorn[standard]>=0.30,<1",
  "pydantic>=2.7,<3", "pydantic-settings>=2.2,<3", "httpx>=0.27,<1",
]
[project.optional-dependencies]
dev = ["pytest>=8.2", "pytest-cov>=5", "ruff>=0.6", "mypy>=1.10", "pre-commit>=3.7", "pyyaml>=6.0"]
analysis = ["numpy>=1.26", "pandas>=2.2", "statsmodels>=0.14"]   # only when ingestion lands
[project.scripts]
atos = "atos.cli:main"
```
**Justification vs alternatives:** `uv` over Poetry — fastest resolver, produces a real lockfile, zero runtime
dependency, and works with plain `pip install -e .` in CI. `ruff` over `flake8+isort+black` — one tool,
one config, 100× faster, formatter included. `mypy --strict` over Pyright — better dataclass/Pydantic plugin
behaviour and it is what the type hints already assume.

### 4.7 Frontend typed client (C10)

**Before** (`App.tsx`, repeated 6×)
```tsx
fetch(`${API_BASE}/runs`).then((r) => r.json()).then(setRuns);
```
**After**
```tsx
// src/api/client.ts
export class ApiError extends Error {
  constructor(public status: number, public detail: string) { super(detail); }
}
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api/v1${path}`, {
    ...init, headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!res.ok) throw new ApiError(res.status, await res.text());
  return res.json() as Promise<T>;
}
export const api = {
  runs: () => request<RunListItem[]>("/runs"),
  backtest: (body: BacktestRequest) => request<BacktestResponse>("/backtest", {
    method: "POST", body: JSON.stringify(body),
  }),
};
```
Then every page uses `useEffect` + `catch` + a visible error banner. That alone fixes six silent-failure paths.

---

# PHASE 5: NORTH STAR ARCHITECTURE

## 5.1 Target architecture

```text
┌──────────────────────────── delivery ─────────────────────────────┐
│  frontend/ (React, typed api/client.ts)     cli.py (thin wrapper) │
└───────────────────────────────┬───────────────────────────────────┘
                                │  DTOs only (Pydantic schemas)
┌───────────────────────────────▼───────────────────────────────────┐
│  api/  routers/*  deps.py (get_settings, get_*_service)  errors.py│
└───────────────────────────────┬───────────────────────────────────┘
                                │  no CLI imports, no SQL, no globals
┌───────────────────────────────▼───────────────────────────────────┐
│  services/  BacktestService  DatasetService  JournalService        │
│             RunService  ResearchService                            │
└───────┬───────────────────────────────┬───────────────────────────┘
        │ domain objects                │ ports (protocols)
┌───────▼──────────────────┐   ┌────────▼──────────────────────────┐
│ runtime/  base|backtest  │   │ db/ (SqliteRepository, EventStore) │
│           replay|live    │   │ journal/  ai/  data/ (ingestion)   │
└───────┬──────────────────┘   └───────────────────────────────────┘
┌───────▼───────────────────────────────────────────────────────────┐
│ kernel/  bus  risk  execution  time     ← pure, no I/O, no clock  │
└───────┬───────────────────────────────────────────────────────────┘
┌───────▼───────────────────────────────────────────────────────────┐
│ domain/  intent  hypothesis  instrument  events   ← no imports    │
└───────────────────────────────────────────────────────────────────┘
                  adapters: execution/{sim,mt5}  ai/{lmstudio}
```

**The one rule that keeps this honest:** arrows point **down only**. `domain/` imports nothing from `atos`.
`kernel/` imports only `domain` + `events`. If a diff makes an arrow point up, reject the diff.

## 5.2 Module responsibility map

| Module | Owns | Must never |
|---|---|---|
| `domain/` | Entities, value objects, invariants | Import SQL, HTTP, LLM, or time |
| `events/` | Canonical event schema (ADR-006) | Contain business rules |
| `kernel/` | Bus, risk gate, planner, clock port | Perform I/O or read wall clock |
| `runtime/` | Composition root per context | Contain strategy logic |
| `execution/` | Venue adapters | Be imported by `kernel/` |
| `strat/` | Strategy modules + manifest | Touch persistence |
| `services/` | Use-case orchestration, transactions | Return ORM/dict rows to the API |
| `db/`, `journal/`, `ai/` | Persistence & external I/O | Contain domain decisions |
| `api/` | HTTP validation & DTO mapping | Resolve dependencies dynamically |

## 5.3 Data-flow pattern (the one true path)

```text
MarketDataEvent ──▶ EventBus.publish ──▶ StrategyHook(state, bar) ──▶ [Intent]
                                                                        │
                                          RiskGate.admit ──▶ admitted? ─┤
                                                                        ▼
                                    ExecutionPlanner.plan ──▶ adapter.submit(plan)
                                                                        │
                              (next bar) adapter.feed_bar ──▶ OrderFilledEvent
                                                                        ▼
                                    OutcomeReporter ──▶ metrics ──▶ JournalEntry ──▶ EventStore
```
Rules: (1) strategies emit `Intent`, never `Order`; (2) only an **admitted** intent becomes a plan;
(3) fills always land on a later bar; (4) every decision is appended to `event_log` with a deterministic id;
(5) anything that reads wall time takes a `Clock`.

## 5.4 API design principles

1. `/api/v1` versioned; resources plural; verbs only for actions (`POST /runs/{id}/journal`).
2. **Status codes are a contract:** 200 read, 201/202 create/accept, 400 malformed, 404 absent, **409 conflict**,
   **422 semantic invalid**, 429 throttled, 500 genuinely unexpected. Today 409/422/429 never occur.
3. Errors are `application/problem+json`: `{type, title, status, detail, instance}`.
4. Every mutating endpoint is idempotent or documents why not (use `Idempotency-Key` for backtests).
5. No response leaks persistence shape (`SELECT *` rows are not a public API — `journal_routes` currently
   passes raw rows into a DTO and relies on Pydantic ignoring extras).
6. Long work returns `202 + run_id`; the client polls `/runs/{id}` or watches the (real) WebSocket.

## 5.5 Conventions guide

```python
# Python
- Python 3.11+, `from __future__ import annotations` at the top of every module
- Type annotations everywhere in `domain/`, `kernel/`, `services/`; mypy --strict there
- No I/O in `domain/`, `kernel/`, `strat/`
- Money/prices: float today; move to Decimal at the boundary before real capital
- Time: always UTC-aware; never `datetime.utcnow()`; always injected `Clock`
- IDs: `run.`/`int.`/`plan.`/`evt.` prefixes; deterministic inside a run
- Errors: typed results for expected domain outcomes, exceptions for programmer error
- One connection factory; no `sqlite3.connect` outside `db/connection.py`
- Docstrings explain *why*; the code explains *what*
```
```ts
// TypeScript
- No `any` in src/ (lint rule); API types generated from OpenAPI or hand-maintained in api/types.ts
- Every fetch through api/client.ts; every page has loading | error | empty | data states
- Components < 150 lines; one default export per file named after the file
```

## 5.6 Decision framework

| Question | Answer |
|---|---|
| **New module?** | Only when it has (a) a distinct reason to change and (b) a boundary that can be a `Protocol`. Otherwise it's a file |
| **Library vs build?** | Library for anything with a spec (HTTP, migrations, CLI, formatting). Build for what *is* the edge: fill model, risk gate, spread construction. Never build a queue, an ORM, or a date parser |
| **Optimize vs ship?** | Profile first. Ship unless it's O(n²) in bars, unbounded in memory, or > 200 ms in a request path. The three fixes in A2/A3/A5 are the only ones justified today |
| **Abstract vs duplicate?** | Duplicate twice; abstract on the third. The `journal/store.py` loops already passed the threshold — abstract them now |
| **Delete vs implement?** | If it isn't in an ADR's "Decision" and isn't tested, delete it. The WebSocket and the journal `generate` stub both fail this test |
| **New ADR?** | Any change to persistence, determinism, execution, or the system boundary. Those four are load-bearing |

---

## Appendix A — Verification log

All commands run in this repository at `baf7de5` on 2026-10-29.

```text
$ python -m pytest -q                 → 82 passed, 1 warning in 0.98s
$ npx tsc --noEmit                    → exit 0  (strict, no errors)
$ ruff check --select F401,F811,F841,E722,B atos tests
                                      → Found 49 errors (20 unused imports, 4 B008, 3 B905, 2 F841, 2 B007)
$ grep -rn "broadcast" atos           → definition only; 0 call sites
$ POST /api/v1/datasets (duplicate)   → 200, then 500
$ POST /api/v1/backtest {"config":{"nope":1}}   → 500
$ POST /api/v1/backtest {"n_flat":-1}           → 200
$ POST /api/v1/backtest {"n_flat":2000000}      → 200 after ~150s (event loop blocked)
$ POST /api/v1/backtest (valid) → GET /api/v1/runs → 0 rows
$ EventBus, 200k bars                 → 174.6 MB traced memory retained
$ synthetic_bars(n_flat=200_000)      → 2.4 s
$ migrate() × 50                      → 10.1 ms (0.20 ms per request path)
$ seeds 42 vs 123                     → identical metrics (total_pnl 101.45); seed ignored by synthetic.py:36
```

Repository facts: 37 Python files / 4,890 lines; 2 TSX files / 284 lines; 92 markdown files / 9,379 lines;
7 ADRs; no `.github/`, no `LICENSE`, no `CONTRIBUTING.md`, no `.env.example`, no Dockerfile, no Makefile,
no lint/type/coverage config, no Python lockfile.

## Appendix B — Finding index

| ID | Severity | One-liner | Phase |
|---|---|---|---|
| C-1 | 🔴 | Runs never persisted; Journal/WS/Run-History inert | A |
| C-2 | 🔴 | Determinism broken by uuid4/wall-clock + false-positive test | A, E |
| C-3 | 🔴 | Unbounded `n_flat`; CPU work on event loop (~150 s stall) | A |
| C-4 | 🔴 | EventBus retains every event (174 MB / 200k bars) | A |
| C-5 | 🟠 | API imports CLI; `__import__` dependency injection; globals | C |
| C-6 | 🟠 | Journal/RAG schema outside migrations (violates ADR-007) | C |
| C-7 | 🟠 | Tests write to repo source tree and production DB | A |
| C-8 | 🟠 | Domain `ValueError` → HTTP 500 instead of 409 | A |
| C-9 | 🟠 | WebSocket manager with zero call sites | A |
| C-10 | 🟡 | Risk accounting mixes quantity and USD | C |
| C-11 | 🟡 | `MAX(seq)` per append; no unique constraint | C |
| C-12 | 🟡 | FK/WAL/timeout only inside `migrate()` | B |
| C-13 | 🟡 | Dead code, unused deps, orphan scripts | B, D |
| C-14 | 🟡 | README documents a repository that does not exist | G |

---

# APPENDIX C — PHASE A IMPLEMENTATION LOG (2026-10-29)

Phase A (Critical Stabilization) plus the tooling guardrails from Phase B were executed on
branch `arena/8aa8903e-amis`. Every claim below was re-verified by re-running the probe that
originally found the defect.

## Before / after, measured

| Finding | Probe | Before | After |
|---|---|---|---|
| **C-1** runs never persisted | `POST /backtest` → `GET /runs` | `0` rows, `run_id="ad-hoc"` | `1` row, `run_id=run.<hex>`, 438 events + 7 journal entries |
| **C-3** unbounded input | `POST /backtest {"n_flat":2000000}` | `200` after ~150 s (event loop blocked) | `422` in **2.9 ms** |
| **C-3** out-of-range | `POST /backtest {"n_flat":-1}` | `200` (accepted) | `422` |
| **C-3** bad config key | `POST /backtest {"config":{"nope":1}}` | `500` | `422` |
| **C-4** bus memory | 200k bars published | **174.6 MB** retained | **0.00 MB** retained, `processed=200000` |
| **C-8** duplicate dataset | `POST /datasets` ×2 | `200`, then `500` | `201`, then **`409`** + `application/problem+json` |
| **C-9** dead WebSocket / stub endpoint | `GET /api/v1/ws/x`, `POST /journal/run/{id}/generate` | `200`/connected, `200` "not implemented" | `404` (removed) |
| **C-7** non-hermetic tests | run suite, inspect repo | `data/atos.db` written; `custom.v2.md` rewritten in package | no file written outside `tmp_path` |
| **C-2** determinism | two runs, same `run_id`, two DBs | event ids `uuid4()`, `occurred_at=now()` | byte-identical event streams (`tests/test_determinism.py`) |
| repo quality gate | `ruff` / `mypy` / `pytest` | 49 ruff findings, 34 mypy errors, no CI | **0 ruff**, **0 mypy (57 files)**, **103 tests pass**, CI added |

Live end-to-end smoke (real uvicorn + built SPA): health `200`, backtest `201`, runs `200`,
run detail `438` events starting `evt.run.ef058b7b0fb2.00000001`, journal `7` entries,
deep-link `/journal` `200`, unknown API path `404` (no longer masked by the SPA fallback).

## What changed

**New modules**

| File | Purpose |
|---|---|
| `backend/atos/errors.py` | Error taxonomy (`NotFoundError`, `ConflictError`, `ValidationError`, `RunStateError`) — transport-agnostic |
| `backend/atos/api/errors.py` | Central mapping to RFC 9457 `application/problem+json` |
| `backend/atos/api/deps.py` | One dependency-resolution path (`Annotated[..., Depends(...)]`), override point for tests |
| `backend/atos/services/backtest.py` | `BacktestService`: run → persist events → run record → journal, atomically |
| `backend/atos/db/connection.py` | Single SQLite factory applying WAL, FK, `busy_timeout=5s`, `synchronous=NORMAL` |
| `backend/atos/db/migrations/003_journal_and_rag.sql` | Journal + RAG schema and the missing `event_log(seq)` index, under ADR-007 discipline |
| `backend/tests/conftest.py` | `client`, `db_path`, `settings` fixtures bound to `tmp_path` |
| `backend/tests/test_determinism.py` | Byte-equality of event streams, replay parity, plan-id determinism |
| `backend/tests/test_hermetic.py` | Guards C-7 so the suite cannot silently regress |
| `.github/workflows/ci.yml` | ruff, ruff-format, mypy, pytest (3.11 + 3.12), frontend build |
| `.pre-commit-config.yaml` | ruff, ruff-format, mypy, hygiene hooks |

**Rewritten for correctness**

| File | Change |
|---|---|
| `kernel/bus.py` | Dropped the unbounded `_published` list; `processed_count` is a counter (C-4) |
| `runtime/base.py` | No per-bar `_state["events"]` retention; one clock tick per bar; deterministic `event_id`/`occurred_at`; run-scoped intent ids; publishes the previously-unemitted `OrderSubmittedEvent`; exposure ledger records notional at admission and releases it on fill (C-10) |
| `domain/intent.py` | `notional_usd` is a domain field, not `metadata["notional_usd"]` primitive obsession; `with_id()` for deterministic identity |
| `kernel/execution.py` | `requested_notional_usd` (which returned *quantity*) → `notional_usd` (which returns notional) |
| `db/event_store.py` | Reuses one connection per run; `BEGIN IMMEDIATE` around `MAX(seq)+1` (C-11); context manager |
| `db/migrate.py` | Each migration + its `schema_version` row commit atomically; returns the applied version |
| `journal/store.py` | 398 → 350 lines *with more features*; schema via migration; 5 duplicated JSON-decode loops → one `_decode_row`; 20 inline imports hoisted; added FTS DELETE trigger; new atomic `replace_for_run()` |
| `research/synthetic.py` | Bars are now a **pure function** of their arguments: fixed epoch, index-derived `event_id` (this is what made the determinism test possible) |
| `api/routes.py` | Backtest runs sync (threadpool, not event loop); typed deps; no `cli` imports; run detail returns real events; WebSocket removed |
| `api/schemas.py` | Bounded `n_flat` (10–50k), `extra="forbid"`, typed `PairsConfigInput`, `Literal` strategy |
| `api/journal_routes.py` | Read-only projections; no `__import__` DI, no globals, no placeholder endpoint |
| `main.py` | Lifespan migrates once per process; error handlers installed; SPA fallback no longer masks API 404s |
| `cli.py` | Uses `BacktestService` (so CLI runs persist); `current_settings()` instead of importing the API layer |
| `config.py` | Env-aware (`ATOS_DB_PATH`, `ATOS_DATA_DIR`); removed the `default=None` + `object.__setattr__` dataclass hack |
| `frontend/src/App.tsx` | Problem-detail error surfacing (409/422 now readable); Journal page reads the real journal API |
| `README.md` | Rewritten to match the repository (was documenting `engine/`, `strategies/`, SQLAlchemy, `frontend/atos-frontend`) |
| `pyproject.toml` | Real `dependencies`, `dev`/`analysis` extras, `[project.scripts] atos`, ruff/mypy/pytest config |

**Tests:** 82 → **103**, all passing in ~1.2 s. The false-positive
`test_golden_config_variations` was replaced by
`test_synthetic_series_is_deterministic_and_seed_independent`, which now asserts the truth —
and, when first written, *caught* that `synthetic_bars` itself was stamping `uuid4()` and
wall-clock into every bar event.

**Breaking changes (intentional, documented):** `POST /backtest` returns `201` (was `200`);
`POST /datasets` returns `201`; duplicate dataset `409` (was `500`); error bodies are
`application/problem+json`; `/api/v1/ws/{run_id}` and `POST /journal/run/{id}/generate` removed;
`GET /api/v1/runs/{id}` now includes the `events` array.

## Deliberately still open

| Finding | Why it is not in this change |
|---|---|
| C-5 residue | `routes.py` still hosts all routers in one module; splitting into `api/routers/*` is Phase C |
| C-6 residue | FTS5 virtual table is still created at runtime (it is an optional SQLite module); base tables moved to migration 003 |
| C-12 | Connection pooling / per-request reuse is Phase B (single factory now exists to build on) |
| C-13 residue | `sqlalchemy`, `pandas`, `numpy`, `statsmodels` removed from runtime deps but not yet from any lockfile (no lockfile exists yet — Phase B2) |
| C-14 residue | No `CONTRIBUTING.md`, no ADR-008+ for this change, no runbook (Phase G) |
| Auth / rate limiting | Phase H; the system remains loopback-only by design |
| `seed` semantics | `synthetic_bars` documents that the seed is inert; making it meaningful belongs with real ingestion (Phase F4) |
| `UP042` (`str, Enum` → `StrEnum`) | Suppressed with a comment in `pyproject.toml`; semantics change (`__str__`), so it is a deliberate refactor, not a lint fix |

---

# APPENDIX D — PHASE B BUILD AND QUALITY INCREMENT (2026-10-30)

This is an incremental continuation of Phase B, **not** a declaration that the
whole phase is complete. The Phase A PR's Python 3.11 and 3.12 CI jobs both
failed at the install step. A clean local reproduction identified the cause:
setuptools rejects `readme = "../README.md"` because it is outside the package
root. A backend-local README fixes editable and distribution builds.

- `backend/uv.lock` now records a cross-platform resolution for Python 3.11/3.12;
  runtime and dev pip requirements are generated from it with version pins and
  hashes. The build backend is pinned separately. CI checks that the lock and
  both exports agree, and the Windows setup installs from the runtime export.
- The Python distribution explicitly includes SQL migrations, prompt templates,
  and the pairs module's manifest/documentation. CI builds a wheel from an
  sdist, installs it in a fresh runtime-only environment, and smoke-tests the
  installed CLI, migrations, prompts, API, and a persisted backtest. Its test
  uses an isolated temporary database. Migration now fails before creating a
  database when no migration scripts are present, instead of reporting success.
- CI enforces an 80% overall backend coverage floor; `Makefile` provides Linux
  and macOS setup/check commands without changing the original no-Docker plan.
- Frontend dependencies were updated, including React Router 7 and Vite 6, and
  the Node requirement now matches their test tooling. Five UI tests cover
  routing, backtest success, server errors, and network failure/retry. The UI
  no longer advertises the removed WebSocket endpoint.
- Local verification: a fresh source copy passed `make install && make check`
  on Python 3.11; backend tests reported approximately 87% coverage. Frontend
  tests/build also passed on Node 20 and 22. `npm audit` and a runtime
  `pip-audit` reported no known vulnerabilities at the time of the check.

Remaining Phase B work includes richer environment/LM Studio configuration,
structured/request-ID logging, actual readiness reporting, and any justified
connection pooling. GitHub CI passed on Python 3.11 and 3.12 on Linux, as did
the frontend job; Windows has not been verified. The local test suite currently
emits a Starlette `httpx` TestClient deprecation warning.

---

# APPENDIX E — PHASE B CONFIGURATION AND READINESS INCREMENT (2026-10-30)

This is another **increment**, not completion of Phase B or a claim that the
system is ready for live trading.

- B7: configuration is now a validated, frozen `pydantic-settings` snapshot.
  Constructor values override environment values, which override an optional
  repository-root `.env`. Database precedence is explicit `db_file`, then
  `ATOS_DB_PATH`, then `ATOS_DATA_DIR/atos.db`. LM Studio's URL, model and
  request/health timeouts are configurable. The API's AI dependency uses these
  settings and the configured storage. Default prompt seeding uses exclusive
  creation so even a malformed existing user file is not overwritten. The public
  AI factory honors the LM settings when no
  explicit LM config is supplied, but retains its legacy storage defaults for
  compatibility. An installed wheel defaults to `~/.atos/data`, not a directory
  inside the Python installation.
- B10: `/api/v1/health` checks an existing database, migration versions and
  required table names, and separately probes the optional LM model list. Core
  failures return `503` readiness JSON; LM Studio being offline or the model not
  being loaded does not block backtests. The old `/api/health` route remains as
  a deprecated compatibility alias rather than being deleted. The UI now renders
  failure states instead of remaining on `Loading...`.
- The readiness probe checks permissions and briefly obtains and rolls back a
  SQLite write lock; it does **not** create a database, run migrations, or
  change application data. SQLite may create transient sidecar files, and
  active writers may cause a transient `503`. These checks do not guarantee a
  future write, complete schema correctness, full integrity, free disk space or
  successful model inference. The LM check uses per-operation timeouts, a
  streaming deadline and a 1 MiB response cap.
- Migration discovery rejects duplicate script versions and sorts numerically.
  The migration runner refuses invalid, duplicate, unknown or out-of-order
  applied histories instead of applying older scripts to a potentially newer or
  inconsistent database. The API still applies migrations at startup, so these
  cases fail startup before readiness can be served.
- Tests isolate developer environment settings and real LM services. Local
  `make check` passed with 175 backend tests and 89.00% coverage, eight frontend
  tests, Ruff, mypy, dependency-lock verification and the frontend build. A
  wheel built from the sdist passed the isolated installed-package smoke test;
  npm audit and runtime pip-audit found no known vulnerabilities at that time.
  The Starlette TestClient deprecation warning remains. Windows has not been
  independently verified for this increment.

Phase B still includes structured/request-ID logging and evaluating justified
connection reuse. The API remains unauthenticated and research-only; live MT5
execution, real market-data ingestion, authentication, and WebSocket streaming
are not implemented.

---

# APPENDIX F — PHASE B OBSERVABILITY INCREMENT (2026-10-31)

This increment addresses request correlation and structured diagnostics without
claiming Phase B or live-trading readiness is complete.

- Each HTTP response gets a fresh server-generated `X-Request-ID`; incoming IDs
  are ignored. A pure ASGI wrapper sits outside FastAPI's server-error handler so
  even unhandled `500` responses receive the header. Context follows concurrent
  async tasks, synchronous AnyIO worker-thread routes and response background
  tasks, and is reset after each request. It is a correlation ID, not identity
  or authentication.
- API and CLI diagnostics use stdlib JSON-lines logging on stderr, with a
  validated `ATOS_LOG_LEVEL`. Setup is idempotent, avoids modifying the root
  logger, and respects an existing `atos` handler. CLI results intentionally
  remain on stdout: replacing those user-facing `print` calls with logger calls
  would change the established CLI contract. Failures and exit codes are
  emitted separately as structured diagnostics.
- The new HTTP event records the method, matched route template, response status,
  duration and request ID; it does not record the raw path, query, body, headers
  or client address. Startup and exception events exclude DB paths, exception
  messages and tracebacks. This is **not** blanket redaction: arbitrary custom
  messages, CLI result output, reverse proxies and third-party/server logs can
  still contain sensitive information. Uvicorn can log unhandled tracebacks. The
  supplied launchers disable its separate raw-URL access log; other deployments
  must configure their own log sinks and access logs.
- Local `make check` passed 206 backend tests at 89.83% coverage, eight frontend
  tests, Ruff, mypy, lock/export verification and the frontend build. A wheel
  built from the sdist passed the isolated runtime smoke, including CLI JSON and
  API request IDs; minimum declared FastAPI, HTTPX, Pydantic and settings
  versions also passed an API/configuration smoke. A real Uvicorn run checked
  200/422/404 request IDs and
  confirmed the ATOS events omitted test query/header/path secrets. `npm audit`
  found no known vulnerabilities at that time. The Starlette TestClient warning
  remains; Windows has not been independently verified.

Connection reuse/pooling remains to be evaluated, as do other later roadmap
items. The API is unauthenticated, market-data ingestion and live execution are
unimplemented, and the system remains research-only.

---

# APPENDIX G — PHASE B SQLITE LIFECYCLE INCREMENT (2026-10-31)

This increment fixes connection ownership without claiming Phase B, pooling, or
live-trading readiness is complete. Python's SQLite connection context manager
commits or rolls back but does **not** close the connection; repository, journal
and RAG operations previously relied on garbage collection to release handles.

- `managed_connection` applies the existing factory pragmas, retains SQLite's
  transaction-context semantics and closes the handle on success, body failure
  or commit failure. The factory also closes a newly opened connection if pragma
  or row-factory initialization fails. Raw `connect` callers own the handle.
- Repository, journal and RAG operations now use this manager without changing
  their transaction boundaries. Journal replacement and RAG batch insertion
  remain atomic; note ingestion retains its prior per-chunk transactions.
  Migration already explicitly closed its handle. Readiness continues to use its
  own short-timeout, read-only connection.
- `EventStore` still lazily reuses one connection per store/run, with one
  transaction per append and `BEGIN IMMEDIATE` for sequence allocation. Its
  caller must close it, normally via the context manager. SQLite's default
  same-thread restriction remains in force; a store is not shared across
  threads. Tests exercise independent concurrent writers and repository calls.
- Local `make check` passed 227 backend tests at 90.77% coverage, eight frontend
  tests, Ruff, mypy, lock/export verification and the frontend build. The
  concurrent writer tests passed 12 consecutive runs. A wheel built from the
  sdist passed an isolated runtime smoke, including managed-handle closure.
  The Starlette TestClient warning remains. Windows has not been independently
  verified for this increment.
- No global pool or request-scoped reuse has been added. Their value needs a
  representative workload, contention/latency measurements and a design for
  thread ownership, transaction isolation and cleanup; closing the last WAL
  connection can also introduce checkpoint overhead. Those are future work, as
  are other later roadmap items. The system remains research-only and
  unauthenticated; live MT5 execution and real market-data ingestion are absent.
