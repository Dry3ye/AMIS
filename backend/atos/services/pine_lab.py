"""Source-preserving input search with chronological selection and a later-period check."""

from __future__ import annotations

import hashlib
import json
import math
import random
import re
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

from atos.connectivity.repository import MarketDataRepository
from atos.db.connection import managed_connection
from atos.db.spec_repository import SpecRepository
from atos.domain.bar_validation import parse_timeframe
from atos.errors import NotFoundError, ValidationError
from atos.research.pine.language import Program, compile_pine
from atos.research.pine.runtime import Runtime
from atos.research.session_sim import SessionBar

WARNINGS = [
    "Experimental Pine v6 subset, not TradingView's compiler. Verify exported "
    "trades in TradingView.",
    "Closed-bar calculations; next-bar orders; nearest-extreme OHLC path; no "
    "tick replay or margin calls.",
    "One position; no pyramiding, partial exits, automatic reversal, "
    "security() or intrabar recalculation.",
    "Drawing handles are inert; source drawings are preserved in export. "
    "Account conversion is identity: use matching quote/account currency.",
    "Spread and extra fees are research costs: match them manually in "
    "TradingView. Open positions remain open at period end.",
    "Input search is exploratory. Repeated searches reuse the later period; "
    "reserve separate fresh data.",
]


def inspect(source: str) -> dict[str, Any]:
    program = compile_pine(source)
    # Execute declaration and input defaults against one bar, without claiming a backtest.
    return {
        "inputs": program.inputs,
        "warnings": WARNINGS,
        "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
    }


def validate_overrides(program: Program, overrides: dict[str, Any]) -> None:
    inputs = {x["name"]: x for x in program.inputs}
    for name, value in overrides.items():
        spec = inputs.get(name)
        if not spec or spec["kind"] not in ("int", "float"):
            raise ValidationError(f"Only numeric input defaults can be searched: {name}")
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            raise ValidationError(f"Invalid numeric input: {name}")
        if spec["kind"] == "int" and int(value) != value:
            raise ValidationError(f"Integer input required: {name}")
        if value < spec.get("minval", -math.inf) or value > spec.get("maxval", math.inf):
            raise ValidationError(f"Input outside its Pine bounds: {name}")


def export_source(program: Program, overrides: dict[str, Any]) -> str:
    """Only replace selected literal defaults; retain the strategy's full body and drawings."""
    validate_overrides(program, overrides)
    lines = program.source.splitlines(keepends=True)
    for spec in program.inputs:
        name = spec["name"]
        if name not in overrides:
            continue
        value = overrides[name]
        replacement = str(int(value)) if spec["kind"] == "int" else repr(float(value))
        index = spec["line"] - 1
        # Inputs with a numeric literal may span lines. Change the first/default argument only.
        tail = "".join(lines[index:])
        pattern = (
            rf"(\b{re.escape(name)}\s*=\s*input\.(?:int|float)\s*\(\s*"
            r"(?:defval\s*=\s*)?)[+-]?\d+(?:\.\d*)?(?:[eE][+-]?\d+)?"
        )

        def replace_default(match: re.Match[str], text: str = replacement) -> str:
            return match[1] + text

        changed, count = re.subn(pattern, replace_default, tail, count=1)
        if count != 1:
            raise ValidationError(
                f"Cannot safely export input {name}; put its numeric default first"
            )
        lines[index:] = changed.splitlines(keepends=True)
    result = "".join(lines)
    compile_pine(result)
    return result


def load_data(db_path: Path, dataset_id: str) -> tuple[list[SessionBar], dict[str, Any]]:
    dataset = MarketDataRepository(db_path).get_dataset(dataset_id)
    if dataset is None:
        raise NotFoundError(f"Unknown dataset: {dataset_id}")
    if dataset.get("rows", 0) > 20000:
        raise ValidationError("Pine Lab currently supports at most 20,000 bars per dataset")
    rows = MarketDataRepository(db_path).load_bars([dataset_id])
    if not rows:
        raise ValidationError("Import actual historical bars before running Pine Lab")
    if len({row.instrument_id for row in rows}) != 1:
        raise ValidationError("Pine Lab requires one instrument per dataset")
    bars = [SessionBar(r.timestamp, r.open, r.high, r.low, r.close) for r in rows]
    timeframe = str(dataset["timeframe"])
    seconds = parse_timeframe(timeframe)
    if seconds < 60 or seconds >= 86400:
        raise ValidationError("Pine Lab supports intraday minute/hour timeframes only")
    if any(
        b.timestamp <= a.timestamp or (b.timestamp - a.timestamp).total_seconds() < seconds
        for a, b in zip(bars, bars[1:], strict=False)
    ):
        raise ValidationError("Dataset bars are not strictly ordered at the declared interval")
    spec = SpecRepository(db_path).get_spec(dataset_id)
    return bars, {
        **dataset,
        "timeframe_minutes": str(seconds // 60),
        "spec": spec["spec"] if spec else {},
    }


def research(db_path: Path, body: Any) -> dict[str, Any]:
    program = compile_pine(body.source)
    bars, dataset = load_data(db_path, body.dataset_id)
    validate_overrides(program, body.overrides)
    # Fixed-risk research: position-sizing inputs must not be tuned to inflate dollar results.
    for name in body.search:
        if re.search(r"risk|qty|quantity|capital|leverage|size", name, re.I):
            raise ValidationError(f"Keep sizing fixed during optimization: {name}")
    choices: dict[str, list[float | int]] = {}
    for name, values in body.search.items():
        for value in values:
            validate_overrides(program, {name: value})
        choices[name] = values
    dates = sorted({b.timestamp.date() for b in bars})
    if len(dates) < 10:
        raise ValidationError("Use at least 10 UTC dates for a chronological research split")
    cut = dates[max(1, min(len(dates) - 1, int(len(dates) * 0.7)))]
    training = [b for b in bars if b.timestamp.date() < cut]
    later = [b for b in bars if b.timestamp.date() >= cut]
    runtime_options = {
        "tick_size": body.tick_size,
        "point_value": body.point_value,
        "timeframe": dataset["timeframe_minutes"],
        "spread": body.spread_price,
        "fee": body.fee_per_fill,
        "max_quantity": body.max_quantity,
    }
    deadline = time.monotonic() + 150

    def simulate(overrides: dict[str, Any], data: list[SessionBar]) -> dict[str, Any]:
        if time.monotonic() > deadline:
            raise ValidationError("Research exceeded its time budget; reduce bars or candidates")
        validate_overrides(program, overrides)
        result = Runtime(program, overrides=overrides, **runtime_options).run(data)
        # Reject JSON-invalid numeric output before saving or comparing candidates.
        try:
            json.dumps(result, allow_nan=False)
        except ValueError as exc:
            raise ValidationError("Strategy produced non-finite accounting") from exc
        return result

    baseline = simulate(body.overrides, training)
    candidates = [{"overrides": body.overrides, "training": baseline, "status": "baseline"}]
    seen = {json.dumps(body.overrides, sort_keys=True)}
    rng = random.Random(1729)
    for _ in range(body.candidates * 20):
        if len(candidates) >= body.candidates or not choices:
            break
        overrides = {
            **body.overrides,
            **{name: rng.choice(values) for name, values in choices.items()},
        }
        key = json.dumps(overrides, sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        # Known MSG invariant; no inverted stop/entry candidates.
        parameters = {x["name"]: overrides.get(x["name"], x["default"]) for x in program.inputs}
        if (
            "stopFib" in parameters
            and "entryFib" in parameters
            and parameters["stopFib"] <= parameters["entryFib"]
        ):
            continue
        result = simulate(overrides, training)
        candidates.append({"overrides": overrides, "training": result, "status": "tested"})

    def score(candidate: dict[str, Any]) -> float:
        result = candidate["training"]
        if result["trade_count"] < body.minimum_trades or result["rejected_orders"]:
            return -math.inf
        return float(result["net_pnl"] - result["max_close_drawdown"] * 0.5)

    selected = max(candidates, key=score)
    qualifies = (
        selected is not candidates[0]
        and score(selected) > max(0, score(candidates[0]))
        and selected["training"]["net_pnl"] > baseline["net_pnl"]
    )
    if not qualifies:
        selected = candidates[0]
    # Later data is never used to choose parameters or decide which script to export.
    baseline_later = simulate(body.overrides, later)
    selected_later = (
        baseline_later if selected is candidates[0] else simulate(selected["overrides"], later)
    )
    exported = export_source(program, selected["overrides"])
    run_id = "pine." + uuid4().hex
    digest = hashlib.sha256(
        "\n".join(
            f"{b.timestamp.isoformat()},{b.open},{b.high},{b.low},{b.close}" for b in bars
        ).encode()
    ).hexdigest()
    report = {
        "run_id": run_id,
        "runtime_version": "pine-subset-v1",
        "dataset_id": body.dataset_id,
        "dataset_sha256": digest,
        "instrument": dataset.get("symbol"),
        "source_sha256": hashlib.sha256(body.source.encode()).hexdigest(),
        "status": "training_candidate" if qualifies else "no_improvement_found",
        "warnings": WARNINGS,
        "split": {
            "training_bars": len(training),
            "later_bars": len(later),
            "later_start": str(cut),
        },
        "costs": runtime_options,
        "baseline_training": baseline,
        "baseline_later": baseline_later,
        "selected_later": selected_later,
        "selected_overrides": selected["overrides"],
        "exported_source": exported,
        "candidates": candidates,
        "minimum_trades": body.minimum_trades,
        "objective": "training net P&L minus 0.5 × close-to-close equity drawdown; "
        "sizing held fixed",
    }
    with managed_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO pine_research (run_id,source,request,report) VALUES(?,?,?,?)",
            (run_id, body.source, body.model_dump_json(), json.dumps(report, allow_nan=False)),
        )
    return report
