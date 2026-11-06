---
title: Historical CSV Import
purpose: Define the first historical market-data import format and its provenance guarantees.
category: Documentation
tags: [market-data, csv, backtest, provenance]
created: 2026-11-06
updated: 2026-11-06
status: implemented-phase-1
---

# Historical CSV Import

Phase 1 accepts operator-supplied historical CSV files. This is a file connector, not a Twelve Data or other live provider integration. Provider entitlement, delay, usage terms, bid/ask availability, and service health must be verified separately before selecting an independent feed for paper trading.

## CSV format

Required header columns are `timestamp,open,high,low,close`. Optional columns are `symbol,volume`. Each file represents one configured provider symbol and one canonical instrument. The `symbol` column, when present, must match the explicitly supplied `--provider-symbol` exactly.

- Timestamps are ISO-8601. A timezone-aware timestamp is converted to UTC; a naive timestamp is explicitly interpreted as UTC.
- Bars must be ordered by strictly increasing timestamp. Duplicate or out-of-order timestamps are rejected.
- Prices must be finite and positive; OHLC bounds must be internally consistent. Optional volume defaults to zero and must be finite and non-negative.
- This first slice stores completed OHLCV bars only. It does not claim bid/ask quotes or a live freshness guarantee.

## Import and provenance

```bash
atos data import-csv \
  --dataset-id ds.eurusd.15m \
  --instrument-id EURUSD \
  --provider-symbol EUR/USD \
  --provider twelve_data \
  --timeframe 15m \
  --csv ./EURUSD-15m.csv
```

The provider name and external symbol are labels supplied by the operator; the CLI does not call that provider. AMIS stores canonical instrument ID, provider symbol/name, timeframe, dataset row count, UTC first/last timestamps, SHA-256 of the exact source bytes, file basename (not the local path), and per-bar provenance. Import is atomic with the dataset registration. Existing databases are upgraded by migration 004 without rewriting existing dataset, journal, or research rows.

## Backtest use

`POST /api/v1/backtest` accepts a `dataset_ids` list. The CLI accepts repeated `--dataset-id` options. The selected datasets are merged in timestamp order; duplicate timestamps for the same canonical instrument are rejected.

A single instrument can be checked through the runtime without making trading decisions:

```bash
atos backtest --strategy research.data_validation --dataset-id ds.eurusd.15m
```

This data-validation replay deliberately emits no orders or fills and must not be interpreted as a strategy performance result. `strat.statarb.pairs` requires every configured leg; its imported-data backtest must include all those canonical instruments and an explicit `--pair`/`config.pairs` mapping.
