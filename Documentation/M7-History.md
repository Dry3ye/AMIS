# Market Data · historical downloads

## Upgrade a local checkout

Stop the API and web server and back up SQLite. Pull main and run `npm ci` inside frontend to install the pinned dukascopy-node CLI. Restart `make dev-api` and `make dev-web` at the repository root. Migration 009 adds a local cache. Run one API worker. This release expects a source checkout with Node on the API server's PATH. Manual CSV imports remain available without provider access.

## First study

1. Open **Market Data**. Pick XAUUSD, US30 or US100. The corresponding Dukascopy symbols are xauusd, usa30idxusd and usatechidxusd. These are provider series, not futures contracts or a guarantee of identical prices at another broker.
2. Select **2025-01-06** through **2025-01-11** for five complete UTC days. The end date is excluded. For 2025 choose 2025-01-01 through 2026-01-01. The importer accepts 1–366 complete days since 2014, capped at 100,000 output bars.
3. Click **Download and review**. Only the requested symbol, time range and download settings are required by the external data service. Use data according to the provider's terms. The CLI is launched directly with fixed options and allowlisted symbols. Downloads use network access. There is no automatic installation or browser challenge recovery.
4. Check paired minutes, median closing spread in price units, dropped buckets, first and last timestamps and warnings. An empty weekday may be a holiday or a feed outage. AMIS cannot tell which without a trading calendar. **Save reviewed history** validates the reviewed revision again and writes the M5 dataset atomically.
5. Click **Open in Strategy Studio**. The selected dataset is carried across. Edit the cost assumptions to match the study. The observed median is a diagnostic and is never silently applied. For an old dataset choose **Audit bars** to check flat sequences, Saturday observations and missing weekdays between the first and last bar. No rows are deleted or rewritten.

## Reproducibility and limits

Each request downloads one side of a UTC chunk of at most 14 days. Pause takes effect after the current part. Re-enter the same instrument and dates to resume after leaving the page. Completed M1 CSV parts are compressed in SQLite, keyed by provider version, symbol, side and date boundaries. The cache persists even if an imported dataset is removed. Existing chunks are reused and there is no automatic refresh for vendor corrections. Retrying a failed network request does not re-fetch successful parts. A closed-only date range may return no usable data.

The pipeline rejects malformed OHLC, out-of-order or duplicate times and timestamps outside the request. It removes zero-volume observations, pairs both sides by minute and excludes unmatched or crossed observations. For each minute it averages corresponding bid and ask OHLC values. High and low can occur at different instants, so midpoint extremes are approximations. The system derives each M5 candle from five complete UTC minutes without forward filling. The partial count excludes wholly absent buckets. M5 volume is omitted because the two quote volumes are not consolidated exchange volume.

The preview revision includes raw part hashes and the M5 CSV. Dataset IDs include its first 12 hex digits. The dataset checksum covers the reconstructed M5 bytes. The source is dukascopy_mid_estimate and origin is imported. This provides a single provider's history without independent verification. Do not compare a bid-only backtest against midpoint results as if only the entry rule had changed.

## Live sample check

For 6–10 January 2025, the following downloads were processed locally and used for five Studio trials per instrument. All 15 samples had fewer than 30 trades. These observations test the pipeline only.

| Instrument | Paired M1 | M5 | Partial buckets dropped | Median M1 closing spread |
|---|---:|---:|---:|---:|
| Gold | 6,840 | 1,368 | 0 | 0.510 |
| US30 | 6,209 | 1,241 | 1 | 4.024 |
| US100 | 6,209 | 1,241 | 1 | 3.427 |

The legacy M5 bid-only Gold download without volume had 1,416 rows in that same window, including 48 flat candles. Flat prices can also occur naturally. Check the raw feed before drawing conclusions.
