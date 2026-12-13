---
title: Session Research — Milestone 0 Baseline
purpose: Record the reviewed HEAD, tool versions, baseline commands, timings and pre-existing state before adding the five-minute session workflow.
category: Documentation
tags:
  - session-research
  - baseline
  - regression
  - milestone
created: 2026-12-13
updated: 2026-12-13
status: active
---

# Milestone 0 — Baseline and contracts

The design brief for this milestone is `AMIS_Design_Brief.md` (engineering handoff,
13 December 2026). This record proves the state of the repository **before** the
session workflow was added, so later regressions can be separated from
pre-existing behaviour.

## Reviewed HEAD

| Item | Value |
| --- | --- |
| Branch | `arena/c3cd4121-amis`, branched from `main` @ `b539b15` |
| Reviewed snapshot in brief | `b539b15226dee80fa6c9c7b1cf60d8616b883dc2` (merge of PR #5) |
| Repository state at branch point | working tree clean, no local commits ahead |

The brief was written against `b539b15`; `git log` confirms this branch was cut
from exactly that commit, so no "adapt to newer implementations" step was
required beyond reading the current tree.

## Tool versions used for the baseline

| Tool | Version |
| --- | --- |
| Python | 3.11.2 |
| Node.js | 22.22.3 |
| npm | 10.9.8 |
| ruff | 0.17.3 |
| mypy | (locked in `backend/requirements-dev.txt`) |
| pytest / pytest-cov | 9.2.0 / 7.1.0 |
| vitest | 4.1.12 |

Dependencies were installed with `make install` (virtualenv + `pip install
--no-deps -r backend/requirements-dev.txt` + editable backend + `npm ci`).
The first `make install` attempt failed during `npm ci` with corrupted tarball
warnings and a partially extracted `node_modules`; removing `node_modules` and
re-running `npm ci` succeeded. This was an environment/cache failure, not a
repository regression.

## Baseline results (recorded 2026-12-13, UTC)

| Check | Command | Result |
| --- | --- | --- |
| Backend tests | `cd backend && pytest --cov=atos --cov-report=term --cov-fail-under=80` | **267 passed**, 93.12% coverage (floor 80%), ~8.1 s |
| Frontend tests | `cd frontend && npm test` | **31 passed** in 3 files, ~6.0 s |
| Lint | `make lint` | clean (ruff check + format) |
| Types | `make typecheck` | `Success: no issues found in 66 source files` |
| Build | `cd frontend && npm run build` | ok, ~3.1 s |

No pre-existing failures. The only warning is the upstream
`StarletteDeprecationWarning` about `httpx` in `fastapi.testclient`; it is not
caused by repository code.

## Baseline synthetic backtest (legacy workflow)

```bash
cd backend && python -m atos.cli backtest --db-path /tmp/atos-baseline/base.db
```

```text
bars=390  fills=12
trade_count=6
total_pnl=101.45
expectancy=16.908333
win_rate=0.166667
payoff_ratio=11.173178
profit_factor=2.234636
sharpe=0.207028
max_drawdown=82.17
turnover=600.0
```

This matches `backend/tests/golden/fixtures.py`
(`statarb_pairs_golden`) exactly, so the legacy pairs pipeline is unchanged and
covered by the golden test.

## Workflow the baseline proves works

`atos data import-csv` → `market_bars` rows + dataset checksum/provenance →
`atos backtest --strategy research.data_validation --dataset-id …` (no orders) →
run row + event log + journal entry → `GET /api/v1/runs/{id}`.

The single-instrument data-validation path already exists and is exercised by
`tests/test_connectivity.py::test_single_instrument_can_be_replayed_for_data_validation_without_orders`.
The session workflow reuses this import/validation service path (extracted in
Milestone 1) instead of adding a second importer.

## Contracts frozen for the new work

See [[ADR-009-Session-Research-Contracts]] and
[[Hypothesis-Session-Models-v1]]. In short:

- Bar timestamps are **UTC bar-open** times; `close_time = open + interval`.
- Signals are evaluated only on completed bars.
- Default execution is `next_open`; a signal at bar-close *t* fills at the
  eligible bar that opens after *t*, with adverse costs.
- One position per instrument, no pyramiding, no partial fills.
- Account currency is USD; costs are USD; quantities honour the instrument
  quantity step.

## Known limitations at baseline

- No historical intraday feed is reachable from this environment (network is
  limited to package registries and GitHub). The five-minute workflow therefore
  ships with **clearly labelled synthetic fixtures** plus a converter contract
  for a real broker export; see [[Session-Research-Runbook]].
- The TradingView reconstruction CSV from the brief is not OHLC data and is
  used only by an arithmetic test (`tests/test_session_reporting.py`), never
  loaded into a dataset.
