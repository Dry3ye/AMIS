# M11 · Forward Lab

Forward Lab follows one registered Studio rule per experiment. It never submits orders. Keep the API on localhost. The research header is a client check and offers no authentication.

## First run

1. Back up the local database and restart the API and web app with `make dev-api` and `make dev-web` in separate terminals. Migration 010 adds forward runs and candles.
2. In [Market Data](M7-History.md), download and review historical data or import CSV. Use XAUUSD, US30 or US100 M5, at most 100,000 bars and at least 48 bars per window. Verify the provider symbol, price basis, tick size and multiplier. Save a rule in Strategy Studio.
3. Open **Forward Lab** at `/forward`. Choose that rule, history and feed. Review spread and slippage in price units and fee per fill in USD. Defaults are illustrative. Start a paper test. The database reader takes one snapshot of the rule, metadata and ordered OHLC. The experiment stores the rule, costs, economics, historical checksum and summaries. Keep the source dataset for reproducing history.
4. Copy the displayed command. In a terminal in `backend`, activate the AMIS Python environment and run it. Keep the process open. Only new candles opening from the next UTC five-minute boundary count. The first result can take ten minutes. Refresh is automatic every 15 seconds. Stopping the runner with Ctrl+C allows later catch-up. **Stop recording** permanently freezes a run, including any open position.

## Feed choices

For Ubuntu use a growing UTF-8 CSV from your provider. Replace the example with actual closed candles using the history's price basis. Use one instrument, ascending timestamps with UTC offsets, and publish complete rows atomically.

```csv
instrument,timestamp,open,high,low,close
XAUUSD,2026-01-05T08:00:00Z,2400,2402,2399,2401
```

```bash
python -m atos.forward_feed RUN_ID --csv /path/to/candles.csv
```

For MT5, use an environment with the optional MetaTrader5 Python module and a signed-in local terminal on the API host. Use the exact canonical symbol, with no broker suffix. The adapter assumes bid candles. For midpoint history it adds half the frozen spread to each OHLC value as an approximation. The simulator applies modeled spread on midpoint fills and omits additional spread on bid history. Verify terminal history depth and clock alignment first. A terminal running under Wine has not been verified.

```bash
python -m atos.forward_feed RUN_ID --mt5
```

Add `--once` for a single poll. Both adapters resume after the last stored open time. The CSV reader scans the file on each poll. MT5 requests a time range from the terminal. Network or terminal failures retry. Malformed input or an API rejection stops the runner for inspection. The local API accepts batches of up to 1,000 completed candles. Duplicate identical submissions are idempotent. Revisions, out-of-order inserts and pre-activation bars are rejected. Gaps count jumps larger than five minutes including scheduled closures. Data is never interpolated. Check gaps before trusting results. A delayed feed can catch up, so timestamp checks alone cannot prove a source was live.

## Interpreting results

The full baseline, each chronological window and the paper sample start flat with independent indicator warm-up. The simulator uses next-open execution, carries exposure across paper updates and leaves end positions open. Only closed trades contribute to reported P&L. The walk-forward gate uses the first window for training. It includes the next window only after at least 30 prior closed trades and positive cumulative prior net P&L across all earlier windows. It evaluates skipped windows hypothetically too. This is a fixed-rule participation test. It does not refit parameters or remove selection bias from rules developed on the same history. The gate never changes the paper strategy.

For a paper ledger, request `GET /api/v1/forward/RUN_ID` with header `X-AMIS-Research: 1` and inspect `paper.ledger`. Candle open and receipt times are stored separately. Each accepted batch replays the full recorded series under the installed simulator and commits bars and results atomically. Replay cost grows with the sample. The limit is 20,000 paper bars per experiment. Start a fresh run after a simulator upgrade or when changing feeds. There is no automatic trading, promotion or retirement.
