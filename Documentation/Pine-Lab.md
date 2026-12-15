# Pine Lab: paste, test, improve inputs, export

Open **Pine Lab** (`/pine`) after updating and restarting AMIS. The API applies
migration 010 on startup. Existing datasets and research remain in place.

## Use your MSG strategy

1. Paste the complete Pine v6 strategy, or open a `.pine` file from your computer. Your strategy source
   stays in your local AMIS database; it is not published to GitHub. Click **Inspect script**. Parsing errors identify the source line.
2. Select imported real history. Pine Lab accepts intraday minute/hour bars, at
   least ten distinct UTC dates and no more than 20,000 bars. There is no synthetic
   fallback. Use Market Data to download or import a suitable date range first.
3. Enter the exact symbol tick size and contract point value. Account and quote
   currencies must match. Confirm spread and extra per-fill fees. The script's
   own commission and slippage settings also apply. These numeric defaults are
   illustrative; they are not auto-certified instrument specifications.
4. Inspect the proposed comma-separated input variations. Sizing inputs such as
   MSG's `riskPct` are held fixed. For an initial MSG experiment, use `rr` values
   `1.5, 2, 2.5`, leaving other input fields blank. This first release changes
   numeric defaults, not strategy conditions or the strategy family.
5. Click **Backtest and improve inputs**. The deterministic search evaluates up
   to 16 total candidates including the baseline. The first 70% of UTC dates
   select the candidate. The objective is training net P&L minus half the
   close-to-close equity drawdown, with a minimum closed-trade count. A candidate
   must improve both that objective and baseline training net P&L and have no
   rejected orders. Otherwise, the baseline is exported with an explicit
   **No qualifying improvement found** result.
6. The selected candidate and baseline then run from fresh state on the later
   dates. Those results do not select parameters or change the export. Repeating
   the research means those dates are no longer untouched: reserve fresh data
   for a final independent test. Compare trade counts, rejected orders, open
   positions, drawdown and costs; a higher training profit alone is not evidence
   of an edge.
7. **Copy Pine** or **Download .pine**. In TradingView, paste into Pine Editor,
   save, add to the same symbol/timeframe chart, and compare Strategy Tester
   trades and settings. Existing TradingView input overrides can supersede the
   exported defaults: reset inputs or add a fresh strategy instance. Full
   source, drawings, entries and exits are retained; only selected numeric
   input defaults change. AMIS does not connect to TradingView's compiler.

Complete source, request, costs, date split, input trials, ledgers, dataset hash
and output are stored in `pine_research`. Reopen **Saved research** or download
the JSON report. This is a separate Pine runtime version `pine-subset-v1`, not
an existing Strategy Studio model or a live execution adapter.

## Compatibility boundary

This is a bounded interpreter for a Pine v6 subset, not arbitrary Pine support.
It never executes Python, JavaScript or model-generated code. Unsupported syntax
and functions fail explicitly. Execution-specific unsupported features fail
when encountered; inspect success is not a TradingView compilation certificate.

Supported:

- Literal inputs, persistent `var` state, assignment/reassignment, series history
  up to 1,000 bars, arithmetic, comparisons, short-circuit logic and ternaries.
- Indented `if`/`else if`/`else`, bounded `for` loops, pure single-expression
  helper functions, arrays and selected `math.*` operations.
- Explicit session windows with IANA timezone conversion, including DST.
- `ta.sma`, `ta.ema`, `ta.highest`, `ta.lowest`, `ta.crossover`, `ta.crossunder`,
  and Wilder `ta.atr`, with lengths at most 500. Like Pine, stateful indicators
  called only conditionally can have discontinuous calculation histories.
- Market/limit entries; absolute stop/limit full-position exits; cancellation;
  next-open market closes; single-position accounting and declared sizing.
- The supplied MSG strategy's trading state and Fibonacci calculations.

Drawings are inert handles during simulation, retained verbatim in export.
A dependency check rejects drawing-derived order decisions. Drawing geometry
cannot be used as an executable price source. No chart rendering occurs in
Pine Lab; the trade ledger is the execution evidence.

Not supported: `request.security`, custom imports/types, multi-timeframe series,
pyramiding, automatic reversal, partial/trailing/relative exits, tick replay,
Bar Magnifier, on-close fills, fill recalculation, limit verification offsets,
margin calls, currency conversion, exchange quantity steps or full Pine library
coverage. There is no LLM rewriting or autonomous promotion in this release.

## Execution assumptions

The strategy evaluates once on each completed bar. New orders cannot fill on
the signal bar. Pending orders fill before the following bar's calculation.
The broker follows TradingView's documented default OHLC path: whichever
extreme is nearer to open comes first, followed by the other extreme and close.
Gaps through eligible orders use the open. Linked exits can fill after an entry
on the same bar, using only the remaining path. Stop/market fills pay declared
slippage; limit fills do not. Order price levels are tick-rounded. Pyramiding
must be zero. Positions remain open at the end of each period.

The equity drawdown shown is sampled at closes, not intrabar drawdown. Spread
is charged as half the full spread per fill, and extra per-fill fees are added
to declared Pine commissions. The initial margin check may reject an entry;
margin calls and liquidation are not simulated. Maximum quantity and runtime,
loop, history, source and array limits bound research resource usage.

Reference: [TradingView strategy execution documentation](https://www.tradingview.com/pine-script-docs/concepts/strategies/).
Parity with TradingView has not been certified. The tests use independent fixtures and explicit,
labelled deterministic prices to verify timing and calculations; they do not
establish profitability or replace real historical validation.

## Local API

Send `X-AMIS-Research: 1`. Keep the API on loopback.

- `POST /api/v1/pine/inspect`: `{ "source": "..." }`
- `POST /api/v1/pine/research`: source, dataset_id, tick_size, point_value,
  optional spread_price, fee_per_fill, max_quantity, overrides, search,
  candidates (1–16), and minimum_trades (default 30).
- `GET /api/v1/pine/runs`: most recent 50 saved run IDs.
- `GET /api/v1/pine/runs/{run_id}`: complete saved report and exported source.

One Pine research request runs per API process. Keep the server running during
research; results are saved only after all comparisons finish. Do not run
multiple API workers for this local workflow.
