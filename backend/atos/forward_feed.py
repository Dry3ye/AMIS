"""Poll a closed-candle CSV or a local MT5 terminal. No order interface."""

import argparse
import csv
import importlib
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

FIELDS = ("open", "high", "low", "close")


def read_csv(path: Path, symbol: str, start: int, end: int) -> list[dict[str, Any]]:
    bars = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["instrument"] != symbol:
                raise ValueError("CSV instrument mismatch")
            stamp = datetime.fromisoformat(row["timestamp"])
            if stamp.tzinfo is None or stamp.microsecond:
                raise ValueError("Use timezone-aware timestamps with whole seconds")
            ts = int(stamp.timestamp())
            if start <= ts < end:
                bars.append(dict(ts=ts, **{k: float(row[k]) for k in FIELDS}))
    return bars


def read_mt5(symbol: str, start: int, end: int, offset: float) -> list[dict[str, Any]]:
    mt = importlib.import_module("MetaTrader5")
    if not mt.initialize():
        raise RuntimeError(mt.last_error())
    try:
        if not mt.symbol_select(symbol, True):
            raise RuntimeError(mt.last_error())
        rates = mt.copy_rates_range(
            symbol,
            mt.TIMEFRAME_M5,
            datetime.fromtimestamp(start, UTC),
            datetime.fromtimestamp(end - 1, UTC),
        )
        if rates is None:
            raise RuntimeError(mt.last_error())
        return [
            dict(ts=int(r["time"]), **{k: float(r[k]) + offset for k in FIELDS})
            for r in rates
            if start <= int(r["time"]) < end
        ]
    finally:
        mt.shutdown()


def poll(client: httpx.Client, key: str, path: Path | None) -> bool:
    run = client.get(key).raise_for_status().json()
    if run["state"] != "active":
        return False
    provider = "csv" if path else "mt5"
    if provider != run["provider"]:
        raise ValueError("Choose the configured feed")
    symbol = run["instrument"]
    start = run["paper"].get("last", run["starts_at"] - 300) + 300
    end = int(time.time()) // 300 * 300
    if end <= start:
        return True
    if path:
        bars = read_csv(path, symbol, start, end)
    else:
        basis = run["economics"]["price_basis"]
        if basis not in ("mid", "bid"):
            raise ValueError("MT5 adapter requires bid or mid history")
        offset = run["costs"]["spread_price"] / 2 if basis == "mid" else 0
        bars = read_mt5(symbol, start, end, offset)
    for i in range(0, len(bars), 1000):
        data = dict(instrument=symbol, provider=provider, bars=bars[i : i + 1000])
        response = client.post(key + "/bars", json=data)
        if response.is_error:
            print(response.text, flush=True)
        response.raise_for_status()
        print("Recorded through", response.json()["last"], flush=True)
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    feed = parser.add_mutually_exclusive_group(required=True)
    feed.add_argument("--csv", type=Path)
    feed.add_argument("--mt5", action="store_true")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    with httpx.Client(
        base_url="http://127.0.0.1:8000/api/v1/forward/",
        headers={"X-AMIS-Research": "1"},
        timeout=120,
        trust_env=False,
    ) as client:
        while True:
            try:
                if not poll(client, args.run_id, args.csv) or args.once:
                    return
            except (httpx.TransportError, RuntimeError) as exc:
                if args.once:
                    raise
                print("Feed unavailable, retrying:", exc, flush=True)
            time.sleep(15)


if __name__ == "__main__":
    main()
