# AMIS 1.0 user guide

Start with the [Ubuntu instructions](../README.md). The launcher keeps Python dependencies under `.venv/amis-release` and runs the compiled interface on port 8000. For the optional paper feed, activate that environment with `source .venv/amis-release/bin/activate` before entering the backend directory.

## Build a strategy

Studio saves named definitions. Identical rules share their original identifier and name. Changing the definition creates a distinct version. Set a trigger, direction, lookback, minimum move, session, stop distance and target. Optional confirmations include a fair value gap, its first retest, a close break and an engulfing candle. Combine moving average, oscillator, higher timeframe, structure, zone and location filters. A strict combination can produce no entries.

Choose **Save version** to register a rule without testing. **Test my rule** saves and runs it. The JSON editor accepts the same rule fields as the controls. Studio cannot execute arbitrary Pine, Python or third-party strategies. The separate Pairs backtest page uses the statistical arbitrage engine.

## History and costs

Market Data combines matched bid and ask minute prices into estimated midpoint candles. Missing minutes can remove entire five-minute bars. Check warnings and compare the provider's session times and symbol with your broker. The review link pre-fills a positive median closing spread when available. It is constant during the study. Slippage and fee defaults are illustrative. Change them to match your study. Reopening a dataset directly uses generic assumptions.

For a CSV, use ascending bar-open timestamps with explicit offsets. The following two lines illustrate the format. A real study requires a longer file.

```csv
timestamp,open,high,low,close
2025-01-06T08:00:00Z,1.24210,1.24250,1.24190,1.24230
2025-01-06T08:05:00Z,1.24230,1.24280,1.24200,1.24265
```

FX quantities are standard lots of 100,000 base units with a 0.01 lot step. One pip is 0.00010. Gold and cash indices use a multiplier of one. Verify this against the actual contract. All P&L is in USD. Spread and slippage are price differences. The fee is a fixed USD amount per fill. Blank risk means one unit or one FX lot. A risk budget sizes positions down to the quantity step after reserving two fixed fees and modeled price costs. Gaps, partial exits and additional fees can exceed that estimate. Positions below minimum size are rejected.

## Interpret the results

Studio evaluates completed candles and normally fills on the next open. If both stop and target are touched on one bar, the stop takes priority. The chart uses source OHLC and shows simulated fills. Spread and slippage can move execution prices outside the visible candle. The equity line sums closed net P&L from zero. It excludes unrealised exposure. The detailed session report includes intrabar drawdown.

Date limits are inclusive UTC calendar days. Each side of a split requires at least 48 bars. Development ends before the split date. Both windows start without an open position and rebuild indicator warm-up independently. Studio closes remaining positions at the end. Forward Lab leaves them open. Repeatedly inspecting the holdout and adjusting the rule makes that period part of development. Neither a positive backtest nor paper promotion guarantees future results.

The run ID depends on the settings and data checksum. Repeating an identical study reopens the recorded run. Export the ZIP for a permanent record. It does not contain raw market history. Keep the dataset to reopen the candle chart. If history is removed or replaced, the ledger remains accessible and chart prices are withheld when the checksum differs.

## Release verification

The following checks used paired Dukascopy minute data from 6 through 17 January 2025. Each London breakout test used a USD 25 sizing budget, the observed median closing spread, zero fixed commission and per-fill slippage of 0.00002 for FX or 0.05 for gold. The split was 13 January. All six windows produced five closed trades each and negative net P&L. This is a functional check with insufficient evidence to estimate performance.

| Market | M5 bars before split | M5 bars after split | Spread | Total closed trades |
| --- | ---: | ---: | ---: | ---: |
| GBP/USD | 1,404 | 1,406 | 0.00009 | 10 |
| EUR/USD | 1,405 | 1,400 | 0.00003 | 10 |
| Gold | 1,368 | 1,367 | 0.51 | 10 |

The release checks exercised historical downloads, two date windows per instrument, saved run retrieval, candle retrieval, archive integrity and paper baseline creation. Browser checks covered the offline sample, the GBP/USD split, chart navigation, export and the paper setup handoff. No live terminal connection or live execution was tested.
