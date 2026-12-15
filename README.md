# AMIS — Automated Market Intelligence System

**AMIS 1.0 — [Pine Strategy Research](Documentation/AMIS-1.0-Pine-Research.md)**

Paste a supported Pine v6 strategy, review AI or built-in rule changes, run
checkpointed research on actual history, compare TradingView trades and export
complete Pine with a reproducible experiment bundle. Open **Pine Research** at
`/pine/research`. The [classic input-only Pine Lab](Documentation/Pine-Lab.md)
remains available at `/pine`.

This is a local research/paper release with a bounded Pine subset. Model editing
requires configured Ollama, consented OpenAI or
[free-only OpenRouter](Documentation/OpenRouter.md); TradingView parity and
profitability are not certified. [Release notes](CHANGELOG.md).

A local-first trading research platform with an event-sourced kernel, historical-data import,
and a hypothesis-first research protocol. The autonomous bot is planned but not implemented yet.

[M10 Atlas discovery](Documentation/M10-Atlas.md) searches local source records and tests a shared candidate across up to three instruments.

[Strategy blocks and managed exits](Documentation/M9-Strategy-Blocks.md) combine closed-candle context with partial exits in Studio and Discovery Lab.

[Ordered strategy confirmations](Documentation/M8-Sequences.md) add candle confirmations and fair value gap retests to AI drafts and manual rules.

[AI Strategy Builder and Discovery Lab](Documentation/M7-Discovery.md) turn notes, captions or selected chart frames into reviewed M5 rules and search for variations.


[Market Data downloads](Documentation/M7-History.md) retrieves paired Dukascopy quotes and builds five-minute history.

[Strategy Studio](Documentation/M7-Studio.md) lets you define M5 strategies and generate alternatives.

See [Intelligence setup and validation](Documentation/M6-Intelligence.md) to compare session strategies offline or with a model.

> **Status: AMIS 1.0 research release — paper-only, not a live trading system.**
> The deterministic kernel is implemented and tested. Historical CSV import now stores bars with
> provenance and feeds the existing backtest path. The autonomous worker is not implemented yet;
> the MT5 monitor remains read-only and live execution is unavailable.

---

## Architecture

```text
AMIS/
├── backend/atos/
│   ├── domain/         # Intent, Hypothesis, Instrument — no I/O, no clock
│   ├── events/         # Canonical event schema (ADR-006)
│   ├── kernel/         # Event bus, risk gate, execution planner, injected Clock
│   ├── runtime/        # backtest / replay / live composition roots
│   ├── execution/      # Venue adapters: SimulatedExchange, Mt5Adapter (rejection stub)
│   ├── connectivity/   # Typed provider/broker ports, exact instrument mapping, CSV history
│   ├── strat/          # Strategy modules (strat/statarb/pairs) + manifest
│   ├── services/       # Use-case orchestration + persistence (BacktestService)
│   ├── observability.py # Structured diagnostics + request context
│   ├── db/             # SQLite connection factory, migrations, event store, repos
│   ├── journal/        # Trade journal + FTS5 search
│   ├── research/       # Metrics (expectancy, Sharpe, drawdown), synthetic harness
│   ├── api/            # FastAPI routers, schemas, dependencies, error mapping
│   └── cli.py          # `atos` command-line interface
├── frontend/           # React 18 + Vite + TypeScript (strict)
├── Architecture/       # System architecture notes
├── Decision Records/   # ADRs 001–008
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
| Autonomous AI bot / OpenRouter worker | ❌ not implemented yet; delivery is Phase 2 |
| Web UI (overview, backtest, runs, journal, datasets) | ✅ implemented |
| Optional MT5 demo monitor | ⚠️ read-only prototype; simulated tests only, XM connection not yet validated |
| Historical market data | ⚠️ CSV import and persisted bars are implemented; independent provider feed certification remains open |
| Live MT5 execution | ❌ not implemented; execution adapter rejects orders |
| Authentication | ❌ absent — do not expose operator controls outside loopback |
| WebSocket run streaming | ❌ removed (was dead code); poll `/api/v1/runs/{id}` |

## Getting started

Requirements: Python 3.11 or 3.12 and Node.js 20, 22, or 24+. On Linux or macOS:

```bash
make install             # create .venv, install locked dev dependencies, npm ci
make test                # backend and frontend tests
make dev-api             # terminal 1: API at http://127.0.0.1:8000
make dev-web             # terminal 2: Vite dev server, proxies /api to the API
```

Alternatively, without `make`:

```bash
python -m venv .venv
source .venv/bin/activate                             # Windows: .venv\Scripts\activate
python -m pip install --no-deps -r backend/requirements-dev.txt
python -m pip install --no-deps -e backend
python -m pip check
uvicorn atos.main:app --app-dir backend --reload --no-access-log  # terminal 1
cd frontend && npm ci && npm run dev                  # terminal 2
```

Windows one-shot runtime setup: `scripts\setup.bat`, then `scripts\run_prod.bat`.
That script installs the smaller runtime-only `backend/requirements.txt`; install
`backend/requirements-dev.txt` as above to run the development checks.
The API also serves the built SPA if `frontend/dist` exists.

### Research dashboard

The web UI provides an overview, backtest lab, run inspector, strategies,
dataset registry and journal. The overview uses the latest 100 runs and up to
200 recent journal entries. Its outcome chart shows **individual journalled
run results**, not an account equity curve; performance figures are in research
units. An empty database shows empty states rather than sample performance.
Health is a snapshot; use **Refresh** to check again.

Synthetic backtests remain deterministic; the accepted seed does not change the current synthetic series. CSV imports store bars and provenance in SQLite and can be supplied to the backtest API as `dataset_ids`. The current pairs strategy requires all configured legs. A single EUR/USD series can be replayed with `research.data_validation`, which deliberately emits no orders or fills; it is not a performance test. The run inspector retrieves the recorded event stream and displays its first 20 events. The UI and API do not provide authentication or live trading; keep them on loopback.

### Optional MT5 demo monitor

An experimental, isolated Docker/Wine terminal and private gateway can show a
**demo-only, read-only** MT5 snapshot of prices and positions. It has no order
endpoint and does not enable the existing MT5 execution adapter. Only simulated
MT5 objects have been used in local tests; the XM installation and connection
still require validation on a Docker-capable host. Use a dedicated XM demo
account with an **investor password**, never a live account or trading password.
The UI and API remain unauthenticated even when the gateway is enabled.

Read the [MT5 demo prototype guide](Documentation/MT5-Demo-Prototype.md) for
safety limitations, secret handling, setup, and troubleshooting before use.

### Configuration

For a source checkout, optionally copy `.env.example` to `.env` at the repository
root. Environment variables override `.env`; explicit `Settings` constructor
arguments take precedence over both. The API caches settings at startup, so
restart it after changing configuration. Empty environment values are ignored.

| Variable | Default | Purpose |
|---|---|---|
| `ATOS_DATA_DIR` | `<repo>/data` | Application data directory |
| `ATOS_DB_PATH` | `<data directory>/atos.db` | SQLite path; overrides `ATOS_DATA_DIR` for the database |
| `ATOS_LOG_LEVEL` | `INFO` | ATOS diagnostic log threshold (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`) |
| `ATOS_MT5_DEMO_GATEWAY_URL` | unset | Optional private gateway HTTP origin; only `127.0.0.1` is allowed |
| `ATOS_MT5_DEMO_GATEWAY_TOKEN_FILE` | unset | Path to the local gateway token file, never the token itself |

For Python callers, database precedence is explicit `db_file` > `ATOS_DB_PATH` >
`data_dir/atos.db`. Paths expand `~`; relative paths resolve from the **process
working directory**. An installed wheel defaults to `~/.atos/data` instead of
writing inside the Python installation and does not auto-load the repository
`.env`; set environment variables explicitly for that case. The retired assistant does not alter the database schema or remove existing journal or research rows.
If you use a custom data directory inside the checkout, add it to your own
Git ignore rules to avoid committing databases or imported market data.

The application has no authentication. Keep the API bound to loopback unless
it is protected by an appropriate access layer.

### Diagnostics and request IDs

The API and CLI emit ATOS diagnostic events as one JSON object per line on
**stderr**; CLI command results remain on stdout. `ATOS_LOG_LEVEL` is
case-insensitive and defaults to `INFO`; use `WARNING` or higher to suppress
successful command and request diagnostics. The application configures only the
`atos` logger, not the root logger; an existing handler on `atos` takes
precedence when embedding the app.

Every HTTP response, including errors, has a server-generated `X-Request-ID`.
A supplied request ID is ignored, and the ID is for correlation—not identity or
authentication. Application code can read `request.state.request_id` or call
`atos.observability.get_request_id()` in the request context. Request events
include the method, matched route template, status and duration, not the raw
path, query string, body, headers or client address. Unexpected-error and journal-failure events include the exception type,
not its text or traceback. These are rules for the ATOS events, not a general
redaction system: custom messages, CLI result output, reverse proxies, and
third-party/ASGI-server logs can still contain sensitive information. Uvicorn
may also print unhandled exception tracebacks, including startup configuration
failures before ATOS logging is initialized. The supplied launchers disable
Uvicorn's separate access log to avoid recording raw request URLs; configure
other servers and log sinks separately.

### SQLite connection ownership

Repository and journal operations use a fresh SQLite connection for each
operation. The connection commits on success, rolls back on error, and is then
closed; existing multi-statement operations retain their transaction boundaries.
Connections use WAL, foreign keys and a five-second busy timeout. The health
probe instead uses a short-timeout, read-only connection.

Library callers can use `atos.db.connection.managed_connection(path)` as a
context manager for the same transaction-and-close behavior. The lower-level
`connect(path)` returns an owned handle that the caller must close: Python's
`with connection:` alone commits or rolls back but does **not** close it.
`EventStore` deliberately reuses a connection within a run; use it as a context
manager or call `close()`, and do not share one store across threads. There is
no global pool or per-request connection reuse; those remain to be evaluated
against real workloads and SQLite's transaction/thread constraints.

### Quality gates and dependency locks

`make check` runs the lock consistency check, Ruff, mypy, backend tests with an
80% coverage floor, frontend tests, and the frontend build. CI runs the backend
checks on Python 3.11 and 3.12 and also builds a wheel from the source archive,
installs it separately, and smoke-tests its migrations, API, and CLI.

`backend/pyproject.toml` declares dependencies; `backend/uv.lock` records the
cross-platform resolution. The two `requirements*.txt` files are generated,
version-pinned pip exports with package hashes, not independent manifests. After
changing dependencies, use `make lock`
(or the following commands on Windows, after installing the dev requirements):

```bash
cd backend
uv lock
uv export --locked --no-header --no-emit-project -o requirements.txt
uv export --locked --no-header --no-emit-project --extra dev -o requirements-dev.txt
```

Review and commit the lockfile and both exports together. Use `make check-lock`
to detect drift without network access.

## CLI

```bash
atos db init                                  # apply migrations
atos data import-csv --dataset-id ds.eurusd.15m --instrument-id EURUSD \
  --provider-symbol EUR/USD --provider twelve_data --timeframe 15m \
  --csv ./EURUSD-15m.csv                      # import bars and retain checksum/provenance
atos backtest --n-flat 180                    # synthetic research backtest
atos backtest --dataset-id ds.leg-a --dataset-id ds.leg-b --pair EURUSD GBPUSD
atos backtest --strategy research.data_validation --dataset-id ds.eurusd.15m
atos run list                                 # see recorded runs
atos run show --run-id run.<id>               # inspect one run
atos dataset register --dataset-id ds.1 --symbol XAUUSD --timeframe 1h --source csv
```

CSV files require the header `timestamp,open,high,low,close`; optional columns are
`symbol,volume`. Timestamps are ISO-8601 (timezone-aware values are normalized to
UTC; naive values are interpreted as UTC). See the [Historical CSV Import guide](Documentation/Historical-CSV-Import.md)
for validation and provenance details. The `--provider` argument labels the source;
this phase does not connect to Twelve Data or another live provider.

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/health` | Core database and migration readiness |
| `GET` | `/api/v1/strategies` | Registered strategies and defaults |
| `POST` | `/api/v1/backtest` | Run a persisted synthetic or imported-data backtest → `201` + `run_id` |
| `GET` | `/api/v1/runs` | Run history |
| `GET` | `/api/v1/runs/{run_id}` | Run detail + recorded events |
| `GET` | `/api/v1/datasets` · `POST` | Dataset registry (`409` on duplicate) |
| `GET` | `/api/v1/journal/{run,recent,search,hypothesis}` | Journal projections |

Most errors use `application/problem+json` (`type`, `title`, `status`, `detail`,
`instance`). Health returns its readiness JSON with `200` when the core database
and migrations are ready, or `503` when the database is unavailable/locked or
its schema is pending, incompatible, or incomplete. The check inspects file
permissions, opens an existing database, and briefly acquires and rolls back a
write lock; it does not create a database, apply migrations, or perform a full
integrity/disk-space check. An active writer may cause a transient `503`.
The API applies migrations separately at startup; it refuses to start if the
database has unknown, duplicate, or out-of-order migration versions, rather
than applying older migrations to a potentially newer or inconsistent database.

The health check is independent of any model provider. The legacy `/api/health` alias uses the same checks and is deprecated. Interactive docs: `/docs`.

## Key principles (ATOS Constitution)

1. **AMIS-managed bot** — the autonomous bot may choose research actions and issue trade decisions; AMIS risk and execution validate every order (ADR-008).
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
