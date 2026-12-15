"""Compare closed trade ledgers, never claim compiler or feed parity from a CSV alone."""

from __future__ import annotations

import csv
import io
import math
from typing import Any

from atos.errors import ValidationError
from atos.research.pine.data import stamp


def number(value: str) -> float:
    result = float(value.strip().replace(",", "").replace("−", "-"))
    if not math.isfinite(result):
        raise ValueError("Non-finite number")
    return result


def parse(text: str, timezone: str) -> list[dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    names = {s.strip().lower(): s for s in reader.fieldnames or []}
    normalized = {
        "entry_time",
        "exit_time",
        "side",
        "entry_price",
        "exit_price",
        "quantity",
        "net_pnl",
    }
    result: list[dict[str, Any]] = []
    if normalized <= names.keys():
        for row in reader:
            try:
                t = {k: row[names[k]] for k in normalized}
                side = t["side"].lower()
                if side not in ("long", "short", "1", "-1"):
                    raise ValueError("Side must be long/short or 1/-1")
                result.append(
                    {
                        **{
                            k: number(t[k])
                            for k in ("entry_price", "exit_price", "quantity", "net_pnl")
                        },
                        "side": 1 if side in ("long", "1") else -1,
                        "entry_time": stamp(t["entry_time"], timezone).isoformat(),
                        "exit_time": stamp(t["exit_time"], timezone).isoformat(),
                    }
                )
            except (ValueError, KeyError, TypeError) as exc:
                raise ValidationError("Malformed normalized trade CSV") from exc
    else:
        trade_id = names.get("trade #") or names.get("trade number")
        kind = names.get("type")
        when = names.get("date and time")
        price = next((v for k, v in names.items() if k == "price" or k.startswith("price ")), None)
        qty = next(
            (v for k, v in names.items() if k.startswith("position size") or k == "contracts"), None
        )
        pnl = next(
            (
                v
                for k, v in names.items()
                if (k.startswith("net p&l") or k.startswith("net profit")) and "%" not in k
            ),
            None,
        )
        if not all((trade_id, kind, when, price, qty, pnl)):
            raise ValidationError(
                "Use an English Strategy Tester List of trades CSV, or normalized "
                "entry_time,exit_time,side,entry_price,exit_price,quantity,net_pnl "
                "columns"
            )
        grouped: dict[str, dict[str, Any]] = {}
        try:
            for row in reader:
                type_text = row[kind].strip().lower()
                if not type_text.startswith(("entry ", "exit ")):
                    raise ValueError("Unknown Type")
                stage = "entry" if type_text.startswith("entry") else "exit"
                pair = grouped.setdefault(row[trade_id], {})
                if stage in pair:
                    raise ValueError("Partial or duplicate fills are not supported")
                pair[stage] = row
            for pair in grouped.values():
                if "entry" not in pair or "exit" not in pair:
                    raise ValueError("Open/unpaired trades must be removed from the comparison CSV")
                a, b = pair["entry"], pair["exit"]
                side_text = a[kind].lower()
                if not any(side in side_text for side in ("long", "short")):
                    raise ValueError("Missing long/short side")
                result.append(
                    {
                        "side": 1 if "long" in side_text else -1,
                        "entry_time": stamp(a[when], timezone).isoformat(),
                        "exit_time": stamp(b[when], timezone).isoformat(),
                        "entry_price": number(a[price]),
                        "exit_price": number(b[price]),
                        "quantity": abs(number(a[qty])),
                        "net_pnl": number(b[pnl]),
                    }
                )
        except (ValueError, TypeError, KeyError) as exc:
            raise ValidationError(f"Invalid Strategy Tester trade rows: {exc}") from exc
    if len(result) > 100000 or not result:
        raise ValidationError("Compare 1–100,000 closed trades")
    for trade in result:
        if (
            trade["entry_price"] <= 0
            or trade["exit_price"] <= 0
            or trade["quantity"] <= 0
            or stamp(trade["exit_time"]) < stamp(trade["entry_time"])
        ):
            raise ValidationError(
                "Trade prices/quantities must be positive and exit must follow entry"
            )
    return sorted(result, key=lambda t: t["entry_time"])


def compare(
    reference: list[dict[str, Any]],
    actual: list[dict[str, Any]],
    *,
    price: float,
    seconds: int,
    quantity: float,
    pnl: float,
) -> dict[str, Any]:
    unused = set(range(len(actual)))
    differences = []
    matched = 0
    for ref in reference:
        options = [
            i
            for i in unused
            if actual[i]["side"] == ref["side"]
            and abs((stamp(actual[i]["entry_time"]) - stamp(ref["entry_time"])).total_seconds())
            <= seconds
        ]
        if not options:
            differences.append({"kind": "missing_in_amis", "reference": ref})
            continue
        index = min(
            options,
            key=lambda i: abs(
                (stamp(actual[i]["entry_time"]) - stamp(ref["entry_time"])).total_seconds()
            ),
        )
        ours = actual[index]
        unused.remove(index)
        fields = []
        if abs((stamp(ours["exit_time"]) - stamp(ref["exit_time"])).total_seconds()) > seconds:
            fields.append("exit_time")
        for field, tolerance in (
            ("entry_price", price),
            ("exit_price", price),
            ("quantity", quantity),
            ("net_pnl", pnl),
        ):
            if abs(ours[field] - ref[field]) > tolerance:
                fields.append(field)
        if fields:
            differences.append(
                {"kind": "different_trade", "fields": fields, "reference": ref, "amis": ours}
            )
        else:
            matched += 1
    for index in sorted(unused):
        differences.append({"kind": "extra_in_amis", "amis": actual[index]})
    return {
        "matched": matched,
        "reference_trades": len(reference),
        "amis_trades": len(actual),
        "difference_count": len(differences),
        "differences_first_200": differences[:200],
        "closed_trade_parity": bool(reference) and not differences,
        "scope": (
            "Closed trades for the selected final-test window only. Match "
            "symbol, history, timezone, costs and TradingView inputs. This does "
            "not certify Pine compiler, tick or feed parity."
        ),
    }
