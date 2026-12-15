"""Additional scalar Pine indicators over completed series; no future observations."""

from __future__ import annotations

import math
from typing import Any

from atos.errors import ValidationError

NAMES = {
    "ta.rsi",
    "ta.rma",
    "ta.wma",
    "ta.stdev",
    "ta.variance",
    "ta.change",
    "ta.mom",
    "ta.roc",
    "ta.cross",
    "ta.rising",
    "ta.falling",
    "ta.barssince",
    "math.sum",
}


def calculate(runtime: Any, node: Any, offset: int, local: dict[str, Any] | None) -> Any:
    name, args = node[1], node[2]
    index = runtime.index - offset
    key = (id(node), index)
    if key in runtime.indicators:
        return runtime.indicators[key]

    def value(expr: Any, back: int = 0) -> Any:
        return runtime.evaluate(expr, offset + back, local)

    if name == "ta.cross":
        a, b = [value(x) for x in args]
        pa, pb = [value(x, 1) for x in args]
        result = False if None in (a, b, pa, pb) else (a > b and pa <= pb) or (a < b and pa >= pb)
    elif name == "ta.barssince":
        previous = runtime.indicators.get((id(node), index - 1))
        result = 0 if value(args[0]) else previous + 1 if previous is not None else None
    else:
        length = int(value(args[1])) if len(args) > 1 else 1
        if not 1 <= length <= 500:
            raise ValidationError("Indicator length must be 1–500")
        if name in ("ta.change", "ta.mom", "ta.roc"):
            current, old = value(args[0]), value(args[0], length)
            result = (
                None
                if current is None or old is None
                else (current - old) / old * 100
                if name == "ta.roc" and old
                else current - old
                if name != "ta.roc"
                else None
            )
        elif name in ("ta.rising", "ta.falling"):
            current = value(args[0])
            previous = [value(args[0], i) for i in range(1, length + 1)]
            result = (
                False
                if current is None or None in previous
                else current > max(previous)
                if name == "ta.rising"
                else current < min(previous)
            )
        elif name == "ta.rsi":
            if index < length:
                return None
            changes: list[Any] = [
                value(args[0], i) - value(args[0], i + 1)
                if value(args[0], i) is not None and value(args[0], i + 1) is not None
                else None
                for i in range(length)
            ]
            if None in changes:
                return None
            previous_up = runtime.indicators.get((id(node), index - 1, "up"))
            previous_down = runtime.indicators.get((id(node), index - 1, "down"))
            up = (
                sum(max(c, 0) for c in changes) / length
                if previous_up is None
                else (previous_up * (length - 1) + max(changes[0], 0)) / length
            )
            down = (
                sum(max(-c, 0) for c in changes) / length
                if previous_down is None
                else (previous_down * (length - 1) + max(-changes[0], 0)) / length
            )
            runtime.indicators[(id(node), index, "up")] = up
            runtime.indicators[(id(node), index, "down")] = down
            result = (
                100.0
                if down == 0 and up > 0
                else 0.0
                if up == 0 and down > 0
                else None
                if up == down == 0
                else 100 - 100 / (1 + up / down)
            )
        else:
            values = [value(args[0], i) for i in range(length)]
            if index + 1 < length or None in values:
                return None
            if name == "ta.rma":
                previous = runtime.indicators.get((id(node), index - 1))
                result = (
                    sum(values) / length
                    if previous is None
                    else (previous * (length - 1) + values[0]) / length
                )
            elif name == "ta.wma":
                result = sum(v * (length - i) for i, v in enumerate(values)) / (
                    length * (length + 1) / 2
                )
            elif name in ("ta.variance", "ta.stdev"):
                biased = (
                    value(args[2])
                    if len(args) > 2
                    else value(node[3]["biased"])
                    if "biased" in node[3]
                    else True
                )
                if not biased and length < 2:
                    return None
                mean = sum(values) / length
                variance = sum((v - mean) ** 2 for v in values) / (length if biased else length - 1)
                result = math.sqrt(variance) if name == "ta.stdev" else variance
            else:
                result = sum(values)
    runtime.indicators[key] = result
    return result
