"""Compare the AMIS session decision stream with a same-history Pine trace."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from atos.data.providers import parse_csv_bars
from atos.errors import ValidationError
from atos.research.pine_parity import PineSignal, compare, parse_pine_signals
from atos.research.pointintime import CompletedBars
from atos.research.session_sim import SessionBar
from atos.strat.session import SessionConfig, SessionStrategy
from atos.strat.session.config import MODELS
from atos.strat.session.strategy import validate_session_bar_spacing


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bars", type=Path)
    parser.add_argument("signals", type=Path)
    parser.add_argument("--instrument", choices=["XAUUSD", "US30", "US100"], required=True)
    parser.add_argument("--model", choices=(*MODELS, "auto"), required=True)
    parser.add_argument("--target", type=float, choices=[1.0, 1.5, 2.0, 2.5], required=True)
    args = parser.parse_args(argv)
    raw = args.bars.read_bytes()
    reference = args.signals.read_bytes()
    rows = parse_csv_bars(
        raw,
        instrument_id=args.instrument,
        provider_symbol=args.instrument,
        start=datetime.min.replace(tzinfo=UTC),
        end=datetime.max.replace(tzinfo=UTC),
        assume_utc=False,
    )
    bars = [SessionBar(row.timestamp, row.open, row.high, row.low, row.close) for row in rows]
    if not bars:
        raise ValidationError("Empty history")
    validate_session_bar_spacing(bars, "5m")
    ts = {b.timestamp for b in bars}
    theirs = parse_pine_signals(reference)
    for ref in theirs:
        if ref.timestamp not in ts or ref.stop_price is None or ref.target_price is None:
            raise ValidationError("Reference requires matching bar opens, stops and targets")
    config = SessionConfig(
        instrument_id=args.instrument,
        models=MODELS if args.model == "auto" else (args.model,),
        auto=args.model == "auto",
        target_r=args.target,
    )
    strategy = SessionStrategy(config)
    ours = []
    visible: CompletedBars[SessionBar] = CompletedBars()
    for idx, bar in enumerate(bars):
        visible = visible.append_bar(bar)
        for sig in strategy(idx, visible):
            ours.append(
                PineSignal(
                    sig.signal_time,
                    sig.model,
                    sig.side,
                    sig.signal_close,
                    sig.stop_price,
                    sig.target_price,
                )
            )
    result = compare(theirs, ours, reference=hashlib.sha256(reference).hexdigest())
    print(
        json.dumps(
            {
                **result.to_dict(),
                "bars_sha256": hashlib.sha256(raw).hexdigest(),
                "bars": len(bars),
                "instrument": args.instrument,
                "model": args.model,
                "target": args.target,
                "scope": "Decision stream only. No execution, calibration or feed certification.",
            },
            indent=2,
            allow_nan=False,
        )
    )
    return 0 if result.parity_established else 2


if __name__ == "__main__":
    raise SystemExit(main())
