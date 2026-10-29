# AMIS — Automated Market Intelligence System

A local-first, deterministic trading platform: an event-sourced kernel, a hypothesis-first
research protocol, and an AI research assistant that never places orders.

> **Status: v0.1 — research platform, not a live trading system.**
> The deterministic kernel is implemented and tested. Market-data ingestion and live venue
> execution are not. See [What works today](#what-works-today).

---

## Architecture

```text
AMIS/
├── backend/atos/
│   ├── domain/         # Intent, Hypothesis, Instrument — no I/O, no clock
│   ├── events/         # Canonical event schema (ADR-006)
│   ├── kernel/         # Event bus, risk gate, execution planner, injected Clock
│   ├── runtime/        # backtest / replay / live composition roots
│   ├── execution/      # Venue adapters: SimulatedExchange, Mt5Adapter (contract only)
│   ├── strat/          # Strategy modules (strat/statarb/pairs) + manifest
│   ├── services/       # Use-case orchestration + persistence (BacktestService)
│   ├── db/             # SQLite connection factory, migrations, event store, repos
│   ├── journal/        # Trade journal + FTS5 search
│   ├── research/       # Metrics (expectancy, Sharpe, drawdown), synthetic harness
│   ├── ai/             # LM Studio client, prompt library, research RAG
│   ├── api/            # FastAPI routers, schemas, dependencies, error mapping
│   └── cli.py          # `atos` command-line interface
├── frontend/           # React 18 + Vite + TypeScript (strict)
├── Architecture/       # System architecture notes
├── Decision Records/   # ADRs 001–007
├── Engine-Research/    # Execution, risk, replay/backtest research
├── Research/           # Quant process, market structure, strategy families
├── Glossary/           # Domain terminology
└── Documentation/      # Audit reports + vault index
```

**The one structural rule:** arrows point down only.
`api → services → runtime → kernel → domain`. `domain/` imports nothing from `atos`;
`kernel/` never performs I/O and never reads the wall clock.

## What works today

| Capability | State |
|---|---|
| Deterministic backtest kernel (no look-ahead fills, injected clock) | ✅ implemented, tested |
| Run persistence (event log + run record + journal) | ✅ implemented |
| Error contract (409 conflict / 422 validation / RFC 9457 bodies) | ✅ implemented |
| Trade journal with FTS5 search | ✅ implemented |
| CLI (`atos db/dataset/run/backtest`) | ✅ implemented |
| AI research assistant (LM Studio, prompt library, RAG) | ✅ implemented, needs a local model |
| Web UI (overview, backtest, runs, journal, datasets) | ✅ implemented |
| Market-data ingestion (`data/`) | ❌ not implemented — only synthetic bars |
| Live MT5 execution | ⚠️ adapter contract + rejection stub only |
| Authentication | ❌ absent — loopback-only by design (ADR-007) |
| WebSocket run streaming | ❌ removed (was dead code); poll `/api/v1/runs/{id}` |

## Getting started

```bash
# Backend (Python 3.11 or 3.12)
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt -e backend

# Run the API (serves the built SPA if frontend/dist exists)
uvicorn atos.main:app --app-dir backend --reload

# Frontend dev server (proxies /api to :8000)
cd frontend && npm install && npm run dev
```

Windows one-shot setup: `scripts\setup.bat`, then `scripts\run_prod.bat`.

### Quality gates (what CI runs)

```bash
cd backend
ruff check . && ruff format --check .
mypy atos
pytest --cov=atos
cd ../frontend && npm run build
```

## CLI

```bash
atos db init                                  # apply migrations
atos backtest --n-flat 180                    # run + persist a backtest
atos run list                                 # see recorded runs
atos run show --run-id run.<id>               # inspect one run
atos dataset register --dataset-id ds.1 --symbol XAUUSD --timeframe 1h --source csv
```

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/health` | Liveness + database path |
| `GET` | `/api/v1/strategies` | Registered strategies and defaults |
| `POST` | `/api/v1/backtest` | Run a persisted backtest → `201` + `run_id` |
| `GET` | `/api/v1/runs` | Run history |
| `GET` | `/api/v1/runs/{run_id}` | Run detail + recorded events |
| `GET` | `/api/v1/datasets` · `POST` | Dataset registry (`409` on duplicate) |
| `GET` | `/api/v1/journal/{run,recent,search,hypothesis}` | Journal projections |

Errors use `application/problem+json` (`type`, `title`, `status`, `detail`, `instance`).
Interactive docs: `/docs`.

## Key principles (ATOS Constitution)

1. **AI is not the trader** — AI assists research; a deterministic engine executes (ADR-002).
2. **Hypothesis-first** — every strategy starts with a falsifiable hypothesis (ADR-005).
3. **Deterministic execution** — same inputs + same run identity ⇒ reproducible event stream.
4. **Strategy families over single strategies** — diversify across uncorrelated families (ADR-004).
5. **Event-sourced** — canonical schema for auditability (ADR-006); SQLite, local-first (ADR-007).

## Documentation

- [ATOS Constitution](ATOS-Constitution.md)
- [Architecture overview](Architecture/Architecture-ATOS-Overview.md)
- [Decision records](Decision%20Records/) — ADR-001 … ADR-007
- [Glossary](Glossary/)
- [Engineering audit (2026-10-29)](Documentation/Codebase-Audit-2026-10-29.md)
- [Vault index](Documentation/_README.md)

## License

Private — all rights reserved.
