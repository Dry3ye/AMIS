# AMIS 1.0 — Pine Strategy Research

Release date: 15 December 2026. This is a local research and paper-testing release.
It does not route broker orders or certify TradingView compatibility/profitability.

## Upgrade and first run

Stop the old API and web server and back up the SQLite database before upgrading.
The API applies migrations 010 and 011 automatically. These add Pine research,
proposal, job, comparison and paper-session tables; existing research is retained.
A previous AMIS version will reject a newer database schema: restore your backup
if you need to roll back the application.

From the project directory, install the locked environment if needed:

```bash
make install
make dev-api
# In another terminal:
make dev-web
```

Open **Pine Research** in the navigation, or `/pine/research`. The original
input-only Pine Lab remains at `/pine`. Keep one API worker on loopback.

1. Paste your complete Pine v6 strategy, or open a local `.pine` file. Click
   **Inspect compatibility**. Errors identify unsupported syntax/functions and
   source lines. A successful inspection is not a TradingView compilation test.
2. Choose actual imported history and optional date bounds. Start is inclusive;
   end is exclusive. Select at least 15 distinct UTC dates and up to 250,000 bars.
   Chart CSV import accepts `time` or `timestamp`, `open,high,low,close` and optional
   `volume`; time can be epoch seconds/milliseconds or ISO-8601. Naive times use
   the explicitly selected IANA timezone. No synthetic fallback is supplied.
3. Review the dataset audit and exact tick size, point value, quantity step,
   minimum quantity, account currency and costs. Stored specifications fill the
   form automatically. They are operator/provider records, not independent broker
   certification. Quote and account currencies must match; FX conversion is not
   inferred. Spread and extra fill fees are additional to declared Pine costs.
4. Draft rule changes with **Built-in rules**, **Ollama**, **OpenAI**, or **OpenRouter**. Built-in
   proposals are deterministic entry-filter experiments and are clearly labelled
   as not AI. Review each hypothesis, source diff and complete candidate before
   checking **Include**. Optionally test built-in variants alongside AI variants.
5. Add numeric input variations if wanted. Blank fields preserve defaults. The
   candidate pool includes the original, requested rule variants and bounded,
   reproducible input combinations. The maximum count includes the baseline.
6. Set candidate, evaluation, runtime and bar budgets. Start research. Progress,
   source snapshots and completed trial results are saved. Browser refresh does
   not stop the worker. **Cancel research** stops at an interpreter check. After
   an API restart, active work is marked **interrupted**; **Resume saved research**
   continues the immutable plan and cached trials. Queued jobs restart on startup.
7. Compare original/selected validation and final results, higher costs,
   walk-forward folds, sensitivity, equity/drawdown charts, candle fills and the
   trade ledger. If no candidate qualifies, the original is exported explicitly.
8. Copy/download complete Pine. Paste it into TradingView Pine Editor, save and
   add it to the same symbol/timeframe. Reset old input overrides or add a fresh
   strategy instance. Import a matching Strategy Tester trade CSV to investigate
   remaining differences. The Strategy Tester must use the same final-period
   range and fresh-state assumptions; AMIS cannot set those remotely.

## What changed from the first Pine Lab

| Capability | Release behavior |
|---|---|
| Strategy logic | Reviewable exact source edits, AI proposals and executable entry-filter variants |
| Input optimization | Up to 128 candidates, with identifiable sizing inputs excluded |
| Research isolation | 60% training, 20% validation, 20% frozen final dates |
| Jobs | Local queue, checkpoints, cancellation, immutable-plan restart/resume |
| History | Date bounds, chart CSV, explicit contract metadata, 250,000 selected bars |
| Execution | Quantity steps/minimums, optional validated lower-timeframe fill paths |
| Validation | Chronological walk-forward selection, validation-only sensitivity, 1.5× cost stress |
| Inspection | Supported-call inventory, line errors, source diffs, execution rejection reasons |
| Results | Original/selected equity and drawdown, candle fill markers, ledgers and UTC entry-hour breakdown |
| Comparison | English Strategy Tester paired-trade CSV or normalized round-trip CSV |
| Reproducibility | ZIP containing source, OHLC, plan, report and checksum manifest; standalone replay CLI |
| Paper tracking | Forward-only completed-bar API/CSV feed using the same interpreter |

## AI configuration and privacy

For free cloud models, follow [OpenRouter setup](OpenRouter.md). Set
`OPENROUTER_API_KEY` and optionally `ATOS_OPENROUTER_MODEL` (default
`openrouter/free`). Select OpenRouter and explicitly consent to sharing source
with OpenRouter and its selected model provider. Paid routes are blocked.

The existing AMIS provider settings are reused. For local AI editing, install an
appropriate model yourself and configure the shell that starts the API:

```bash
export ATOS_OLLAMA_MODEL='your-installed-model-name'
make dev-api
```

Ollama must run at `http://127.0.0.1:11434`. For OpenAI, configure
`ATOS_OPENAI_MODEL` and `OPENAI_API_KEY` on the server. Only select OpenAI after
checking the workbench's explicit cloud-consent option. That action sends source
and the research goal to OpenAI and can incur API charges. Historical training,
validation and final-test prices/results are not included in the drafting request.
Provider readiness is configuration detection, not a connectivity certificate.

Models return bounded exact-text edits and falsifiable hypotheses, not Python,
JavaScript or shell commands. Every accepted proposal is re-parsed as supported
Pine, and execution settings/position-sizing expressions and dependencies are
protected. Invalid edits are listed as rejected. User helper functions used by
sizing are protected too. Numeric research can vary approved non-sizing inputs
separately. Inputs feeding quantity calculations are locked, even when they
also affect entry/stop prices. This is conservative: a desired edit touching a sizing dependency
can be rejected and must be made deliberately in the original source first.

Source and outputs remain in the local database unless an explicit cloud draft
is requested. An experiment ZIP contains strategy source and price data; share
it deliberately. The repository contains independent synthetic test fixtures,
not the user's supplied MSG source.

## Selection and evaluation contract

The first floor(60% of UTC dates) trains candidates; the next dates through
floor(80%) form validation; the remainder is final. Each simulation starts fresh
from its window's first bar. History and broker state are not carried across
splits. Indicator warmup is therefore part of each window; account for that
when comparing TradingView runs.

The objective is net closed P&L minus half close-sampled equity drawdown, subject
to minimum trades and zero rejected orders. The top three positive training
candidates plus the baseline are evaluated on validation. A changed strategy
must improve the baseline objective in both periods to be selected; otherwise
the baseline is retained. Selection is saved before final performance is
computed. Final results can flag the candidate as failing an exploratory screen,
but cannot choose another parameter set or alternate candidate.

The final window is reserved when a job is submitted and marked exposed before
its first final simulation. Reuse with the same dataset fingerprint is blocked
unless explicitly acknowledged, and acknowledged reuse is labelled exploratory.
A cancelled/failed study releases a reservation only if final evaluation never
started. External inspection, changed dataset fingerprints and other research
can still contaminate a holdout; AMIS cannot prove that data has never been seen.

Each walk-forward fold selects from the original frozen pool on earlier
**development** dates and evaluates the following dates. Final dates never enter
these folds. Sensitivity perturbs selected numeric overrides by approximately
±10% within Pine bounds and evaluates validation only. No sensitivity report is
invented for a pure rule variant with no numeric overrides.

Higher-cost testing re-simulates the frozen strategy with 1.5× spread, extra fill
fees, declared commission and declared market/stop slippage. This does not model
liquidity shortages or certify execution. Profit factor, mean R, entry-hour
breakdowns, traded dates and exploratory date-cluster bootstrap intervals are
reported. Small samples and adaptive selection limit interpretation.

## Execution and compatibility boundary

The interpreter runs Pine v6 expressions, persistent state, history references,
conditionals, bounded ascending loops, pure single-expression helpers and arrays.
It supports selected `math.*` operations, explicit IANA session windows, and
SMA/EMA/WMA/RMA, ATR, RSI, rolling extremes, variance/stdev, change/momentum/ROC,
crossovers and selected series predicates. See the live **capabilities** endpoint
for the exact inventory. Missing/conditionally calculated series and unsupported
Pine semantics require comparison; this is not the complete TradingView runtime.

Single-position market and limit entries, cancellations, next-open closes and
absolute full-position stop/limit exits are supported. New orders become eligible
on the next bar. Default fills follow the nearest-extreme OHLC path. Limit fills
do not receive market slippage; market/stop fills do. Prices are tick-rounded and
quantities are rounded down to the configured step, then checked against limits.
Pine v6 default initial capital is one million unless explicitly set in source.

Optional lower-timeframe history must match the instrument, divide the parent
interval, cover every selected parent candle and aggregate to matching OHLC.
Missing/mismatched intrabars fail; no unlabelled fallback occurs. Lower bars refine
fills only: the script still calculates once per completed parent bar. Fill times
can therefore include intrabar timestamps. Open positions remain open at each
period end. Equity drawdown is sampled at parent closes, not an intrabar maximum.

Drawings are inert handles during research and preserved in output. Drawing-
derived trading decisions are rejected. Unsupported features include arbitrary
imports/libraries, `request.security`, multi-timeframe expressions, pyramiding,
automatic reversal, partial/trailing/relative exits, tick/on-close recalculation,
margin calls and currency conversion. Unsupported behavior is not substituted
with a different Studio rule.

TradingView documents the default [broker emulator](https://www.tradingview.com/pine-script-docs/concepts/strategies/)
and [Bar Magnifier](https://www.tradingview.com/support/solutions/43000669285-what-is-bar-magnifier-backtesting-mode/).
AMIS comparison tooling does not establish certified parity with either service.

## TradingView trade comparison

Import an English Strategy Tester **List of trades** CSV with entry/exit rows,
trade number, date/time, price, position size and net P&L. Partial/unpaired fills
are rejected. Alternatively use:

```text
entry_time,exit_time,side,entry_price,exit_price,quantity,net_pnl
```

Side is `long`/`short` or `1`/`-1`; timestamps must have an explicit timezone or
use the selected reference timezone. Include only trades entered in the study's
final window. Price/time/quantity/P&L tolerances are recorded. The comparison
reports missing, extra and differing trades rather than declaring two systems
identical. It is saved separately from selection results.

## Reproducible experiment bundles

Download the ZIP from a completed job and replay its selected final-period run:

```bash
python -m atos.research.pine.reproduce AMIS_Experiment.zip
```

The replay checks member hashes, the recorded runtime version and OHLC identity,
then compares counts, P&L, drawdown and rejected orders. ZIP members are never
extracted or executed. The manifest detects accidental changes; it is not a
signature or proof of authenticity. Use the recorded release/runtime version.

## Forward paper feed

Start a paper session from a completed study without lower-timeframe fills. It
warms up on at most the last 1,000 historical bars with a flat broker and trading
disabled, then accepts new completed parent bars after session creation. This is
not a continuation of hypothetical historical positions. Strategies requiring
longer warmup/state may need additional validation. `barstate.islast` is rejected
for paper sessions because replaying appended bars could change earlier decisions.

Upload matching new-bar CSVs in the workbench or POST to
`/api/v1/pine-workbench/paper/{session_id}/bars` with `csv`, `timezone`,
`instrument` and `timeframe`. Include `X-AMIS-Research: 1`. Accepted bars cannot
be rewritten; identical repeated bars are idempotent. Concurrent updates use a
revision check. Sessions and accepted bars survive restarts. Paper execution
replays the same deterministic interpreter and does not contact a broker.

This release supplies the local feed endpoint and CSV UI, not an automatic live
market-data subscription. A local provider/automation can submit completed bars.

## Local API groups

All workbench routes are under `/api/v1/pine-workbench`, require the local
research header and are documented in FastAPI `/docs`:

- `GET capabilities`, `POST inspect`
- `GET datasets`, `POST datasets/import`, `GET datasets/{id}`
- `POST proposals`, `POST preview`
- `POST jobs`, `GET jobs`, `GET jobs/{id}`, `POST jobs/{id}/cancel` or `/resume`
- `GET jobs/{id}/pine` or `/bundle`
- `POST compare`, `GET jobs/{id}/comparisons`
- `POST/GET paper`, `GET paper/{id}`, `POST paper/{id}/bars` or `/stop`

Run only one API worker. Jobs are bounded at 128 candidates, 2,000 evaluations,
250,000 selected bars and operator-selected time budgets. Completed checkpoints
are reused after restart; no new model call changes a resumed plan. This release
has no live-trading promotion or profitability guarantee.
