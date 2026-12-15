"""Closed-bar Pine runtime with bounded, single-position OHLC execution.

No generated Python, imports, filesystem or network access is exposed to scripts.
"""

from __future__ import annotations

import math
import re
import time as clock
from collections import defaultdict, deque
from collections.abc import Callable
from datetime import UTC
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from atos.errors import ValidationError
from atos.research.pine.indicators import NAMES, calculate
from atos.research.pine.language import Node, Program, Statement
from atos.research.session_sim import SessionBar


class Runtime:
    def __init__(
        self,
        program: Program,
        *,
        tick_size: float,
        point_value: float,
        timeframe: str,
        spread: float = 0,
        fee: float = 0,
        overrides: dict[str, Any] | None = None,
        max_quantity: float = 1e9,
        quantity_step: float | None = None,
        minimum_quantity: float = 0,
        record_curve: bool = False,
        cancelled: Callable[[], bool] | None = None,
        max_seconds: float = 30,
        instruction_limit: int = 5_000_000,
        execution_bars: dict[str, list[SessionBar]] | None = None,
        trade_start: int = 0,
        cost_multiplier: float = 1,
    ):
        self.quantity_step = quantity_step
        self.minimum_quantity = minimum_quantity
        self.record_curve = record_curve
        self.cancelled = cancelled
        self.instruction_limit = instruction_limit
        self.execution_bars = execution_bars or {}
        self.trade_start = trade_start
        self.cost_multiplier = cost_multiplier
        self.curve: list[dict[str, Any]] = []
        self.fill_timestamp = ""
        self.program = program
        self.tick = tick_size
        self.point = point_value
        self.timeframe = timeframe
        self.spread = spread
        self.fee = fee
        self.overrides = overrides or {}
        self.max_quantity = max_quantity
        self.env: dict[str, Any] = {}
        self.history: dict[str, deque[Any]] = defaultdict(lambda: deque(maxlen=1001))
        self.functions = program.functions
        self.settings: dict[str, Any] = {}
        self.orders: dict[str, dict[str, Any]] = {}
        self.exits: dict[str, dict[str, Any]] = {}
        self.position: dict[str, Any] | None = None
        self.trades: list[dict[str, Any]] = []
        self.cash = 10000.0
        self.peak = self.cash
        self.drawdown = 0.0
        self.indicators: dict[tuple[Any, ...], Any] = {}
        self.steps = 0
        self.index = 0
        self.deadline = clock.monotonic() + max_seconds
        self.bars: list[SessionBar] = []
        self.rejections = 0

    def run(self, bars: list[SessionBar]) -> dict[str, Any]:
        self.bars = bars
        for index, bar in enumerate(bars):
            self.index = index
            if index % 128 == 0:
                self.check_budget()
            for execution_bar in self.execution_bars.get(bar.timestamp.isoformat(), [bar]):
                self.fill_timestamp = execution_bar.timestamp.isoformat()
                self._broker(execution_bar)
            self.env.update(
                open=bar.open,
                high=bar.high,
                low=bar.low,
                close=bar.close,
                hl2=(bar.high + bar.low) / 2,
                hlc3=(bar.high + bar.low + bar.close) / 3,
                ohlc4=(bar.open + bar.high + bar.low + bar.close) / 4,
                bar_index=index,
                time=int(bar.timestamp.timestamp() * 1000),
            )
            self.execute(self.program.statements)
            if (
                len(self.env) > 200
                or sum(len(v) for v in self.env.values() if isinstance(v, list)) > 2000
            ):
                raise ValidationError("Pine variable/array storage budget exceeded")
            equity = self.equity(bar.close)
            self.peak = max(self.peak, equity)
            self.drawdown = max(self.drawdown, self.peak - equity)
            if self.record_curve:
                self.curve.append(
                    {
                        "time": bar.timestamp.isoformat(),
                        "equity": equity,
                        "drawdown": self.peak - equity,
                    }
                )
            for name, value in self.env.items():
                self.history[name].append(value.copy() if isinstance(value, list) else value)
        return {
            "trades": self.trades,
            "trade_count": len(self.trades),
            "net_pnl": sum(t["net_pnl"] for t in self.trades),
            "equity": self.equity(bars[-1].close) if bars else self.cash,
            "max_close_drawdown": self.drawdown,
            "win_rate": sum(t["net_pnl"] > 0 for t in self.trades) / len(self.trades)
            if self.trades
            else None,
            "open_position": self.position,
            "pending_orders": len(self.orders),
            "equity_curve": self.curve,
            "rejected_orders": self.rejections,
        }

    def equity(self, price: float) -> float:
        if not self.position:
            return self.cash
        p = self.position
        return float(
            self.cash
            + (price - p["entry_price"]) * p["side"] * p["quantity"] * self.point
            - p["entry_cost"]
        )

    def round_price(self, value: Any) -> float | None:
        if value is None:
            return None
        if not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            raise ValidationError("Order prices must be positive and finite")
        return math.floor(value / self.tick + 0.5) * self.tick

    def _cost(self, price: float, qty: float) -> float:
        commission = float(self.settings.get("commission_value", 0))
        if (
            self.settings.get("commission_type", "strategy.commission.percent")
            == "strategy.commission.percent"
        ):
            commission *= abs(price * qty * self.point) / 100
        return self.spread * qty * self.point / 2 + self.fee + commission * self.cost_multiplier

    def _close(self, price: float, reason: str, stop: bool = False) -> None:
        if not self.position:
            return
        p = self.position
        if stop:
            price -= (
                p["side"]
                * float(self.settings.get("slippage", 0))
                * self.tick
                * self.cost_multiplier
            )
        pnl = (price - p["entry_price"]) * p["side"] * p["quantity"] * self.point
        pnl -= p["entry_cost"] + self._cost(price, p["quantity"])
        self.cash += pnl
        self.trades.append(
            {
                **p,
                "exit_time": self.fill_timestamp or self.bars[self.index].timestamp.isoformat(),
                "exit_price": price,
                "net_pnl": pnl,
                "net_r": pnl / p["planned_risk"] if p.get("planned_risk", 0) > 0 else None,
                "reason": reason,
            }
        )
        self.position = None
        self.exits = {k: v for k, v in self.exits.items() if v.get("from_entry") != p["id"]}

    def _broker(self, bar: SessionBar) -> None:
        # Default TradingView OHLC path: nearest extreme to open comes first.
        path = (
            [bar.open, bar.high, bar.low, bar.close]
            if abs(bar.open - bar.high) < abs(bar.open - bar.low)
            else [bar.open, bar.low, bar.high, bar.close]
        )
        if self.position and self.position.pop("close_next", False):
            self._close(bar.open, "market_close", True)
        for segment, (start, end) in enumerate(zip(path, path[1:], strict=False)):
            cursor = start
            for _ in range(8):
                events: list[tuple[float, int, str, float]] = []
                if self.position:
                    p = self.position
                    for order in self.exits.values():
                        if order.get("from_entry") not in (None, p["id"]):
                            continue
                        for kind in ("stop", "limit"):
                            level = order.get(kind)
                            if level is None:
                                continue
                            gap = (
                                segment == 0
                                and cursor == start
                                and (
                                    (start <= level if p["side"] == 1 else start >= level)
                                    if kind == "stop"
                                    else (start >= level if p["side"] == 1 else start <= level)
                                )
                            )
                            if gap or min(cursor, end) <= level <= max(cursor, end):
                                price = start if gap else level
                                events.append(
                                    (abs(price - cursor), 0 if kind == "stop" else 1, kind, price)
                                )
                else:
                    for key, order in self.orders.items():
                        limit = order.get("limit")
                        marketable = limit is None or (
                            start <= limit if order["side"] == 1 else start >= limit
                        )
                        gap = segment == 0 and cursor == start and marketable
                        if gap or (
                            limit is not None and min(cursor, end) <= limit <= max(cursor, end)
                        ):
                            assert limit is not None or gap
                            price = float(start if gap else limit if limit is not None else start)
                            events.append((abs(price - cursor), 2, key, price))
                if not events:
                    break
                _, priority, key, price = min(events)
                cursor = price
                if priority < 2:
                    self._close(price, "stop" if key == "stop" else "target", key == "stop")
                    # Avoid re-entry from stale pending orders on the same segment.
                    break
                order = self.orders.pop(key)
                quantity = order["qty"]
                if quantity is None:
                    default = float(self.settings.get("default_qty_value", 1))
                    mode = self.settings.get("default_qty_type", "strategy.fixed")
                    quantity = (
                        default
                        if mode == "strategy.fixed"
                        else (
                            self.cash * default / 100
                            if mode == "strategy.percent_of_equity"
                            else default
                        )
                        / (price * self.point)
                    )
                if self.quantity_step:
                    quantity = math.floor(quantity / self.quantity_step + 1e-9) * self.quantity_step
                if (
                    quantity < self.minimum_quantity
                    or not math.isfinite(quantity)
                    or not 0 < quantity <= self.max_quantity
                    or self.cash <= 0
                ):
                    self.rejections += 1
                    continue
                if order.get("limit") is None:
                    price += (
                        order["side"]
                        * float(self.settings.get("slippage", 0))
                        * self.tick
                        * self.cost_multiplier
                    )
                margin = float(
                    self.settings.get("margin_long" if order["side"] == 1 else "margin_short", 100)
                )
                if quantity * price * self.point * margin / 100 > self.cash:
                    self.rejections += 1
                    continue
                stop = next(
                    (
                        v.get("stop")
                        for v in self.exits.values()
                        if v.get("from_entry") in (None, key) and v.get("stop") is not None
                    ),
                    None,
                )
                planned_risk = abs(price - stop) * quantity * self.point if stop is not None else 0
                self.position = {
                    "planned_risk": planned_risk,
                    "signal_time": order.get("signal_time"),
                    "id": key,
                    "side": order["side"],
                    "quantity": quantity,
                    "entry_price": price,
                    "entry_time": bar.timestamp.isoformat(),
                    "entry_cost": self._cost(price, quantity),
                }
                # Continue from entry so linked exits can fill later in this bar.

    def check_budget(self) -> None:
        if self.cancelled and self.cancelled():
            raise ValidationError("Research cancelled")
        if clock.monotonic() > self.deadline:
            raise ValidationError("Pine simulation time budget exceeded")

    def execute(self, statements: list[Statement]) -> None:
        for statement in statements:
            self.steps += 1
            if self.steps % 1000 == 0:
                self.check_budget()
            if self.steps > self.instruction_limit:
                raise ValidationError("Pine instruction budget exceeded")
            try:
                if statement.kind == "assign":
                    if not statement.persistent or statement.name not in self.env:
                        if (
                            statement.name in self.overrides
                            and statement.value[0] == "call"
                            and statement.value[1].startswith("input.")
                        ):
                            self.env[statement.name] = self.overrides[statement.name]
                        else:
                            self.env[statement.name] = self.evaluate(statement.value)
                elif statement.kind == "if":
                    self.execute(
                        statement.body if self.evaluate(statement.value) else statement.otherwise
                    )
                elif statement.kind == "for":
                    start, end = [int(self.evaluate(n)) for n in statement.value]
                    if end < start:
                        raise ValidationError("Descending for loops are unsupported")
                    if abs(end - start) > 100:
                        raise ValidationError("Loop exceeds 100 iterations")
                    for value in range(start, end + 1):
                        self.env[statement.name] = value
                        self.execute(statement.body)
                else:
                    self.evaluate(statement.value)
            except (
                ValueError,
                TypeError,
                KeyError,
                IndexError,
                ZeroDivisionError,
                OverflowError,
                RecursionError,
                ValidationError,
            ) as exc:
                raise ValidationError(f"Line {statement.line}, bar {self.index}: {exc}") from exc

    def evaluate(self, node: Node, offset: int = 0, local: dict[str, Any] | None = None) -> Any:
        kind = node[0]
        if kind == "literal":
            return node[1]
        if kind == "list":
            return [self.evaluate(x, offset, local) for x in node[1]]
        if kind == "name":
            name = node[1]
            if local and name in local:
                return local[name]
            if offset:
                values: Any = self.history.get(name, [])
                if name in self.env or values:
                    return (
                        values[-offset]
                        if len(values) >= offset
                        else (False if isinstance(self.env.get(name), bool) else None)
                    )
            if name in self.env:
                return self.env[name]
            p = self.position
            special = {
                "strategy.position_size": p["side"] * p["quantity"] if p else 0,
                "strategy.position_avg_price": p["entry_price"] if p else None,
                "strategy.equity": self.equity(self.env.get("close", 0)),
                "strategy.closedtrades": len(self.trades),
                "strategy.opentrades": int(p is not None),
                "strategy.initial_capital": self.settings.get("initial_capital", 1000000),
                "barstate.isconfirmed": True,
                "barstate.isfirst": self.index == 0,
                "barstate.islast": self.index == len(self.bars) - 1,
                "barstate.ishistory": True,
                "syminfo.mintick": self.tick,
                "syminfo.pointvalue": self.point,
                "timeframe.period": self.timeframe,
                "strategy.long": 1,
                "strategy.short": -1,
            }
            if name in special:
                if offset and name.startswith("strategy."):
                    raise ValidationError(
                        "History on broker properties is unsupported; assign it to a variable first"
                    )
                return special[name]
            if name.startswith(("color.", "line.style_", "label.style_", "size.", "strategy.")):
                return name
            raise ValidationError(f"Unknown Pine variable: {name}")
        if kind == "history":
            extra = self.evaluate(node[2], offset, local)
            if not isinstance(extra, int) or not 0 <= extra <= 1000:
                raise ValidationError("History offset must be an integer from 0 to 1000")
            return self.evaluate(node[1], offset + extra, local)
        if kind == "ternary":
            return self.evaluate(
                node[2] if self.evaluate(node[1], offset, local) else node[3], offset, local
            )
        if kind == "unary":
            value = self.evaluate(node[2], offset, local)
            if node[1] == "not":
                return not value
            return None if value is None else -value if node[1] == "-" else value
        if kind == "binary":
            op = node[1]
            a = self.evaluate(node[2], offset, local)
            if op == "and":
                return bool(a) and bool(self.evaluate(node[3], offset, local))
            if op == "or":
                return bool(a) or bool(self.evaluate(node[3], offset, local))
            b = self.evaluate(node[3], offset, local)
            if a is None or b is None:
                return False if op in ("==", "!=", ">", "<", ">=", "<=") else None
            if op == "+":
                return a + b
            if op == "-":
                return a - b
            if op == "*":
                return a * b
            if op == "/":
                return a / b if b else None
            if op == "%":
                return a % b if b else None
            return {
                "==": lambda: a == b,
                "!=": lambda: a != b,
                ">": lambda: a > b,
                "<": lambda: a < b,
                ">=": lambda: a >= b,
                "<=": lambda: a <= b,
            }[op]()
        if kind == "call":
            name, args, kwargs = node[1:]
            if name in NAMES:
                return calculate(self, node, offset, local)
            if name.startswith("ta."):
                return self.indicator(node, offset, local)
            if name in self.functions:
                if offset:
                    raise ValidationError(
                        "History on user-function results must be assigned to a variable first"
                    )
                parameters, body = self.functions[name]
                values = [self.evaluate(x, offset, local) for x in args]
                if len(parameters) != len(values):
                    raise ValidationError(f"{name}: wrong argument count")
                return self.evaluate(body, offset, dict(zip(parameters, values, strict=True)))
            values = [self.evaluate(x, offset, local) for x in args]
            options = {k: self.evaluate(v, offset, local) for k, v in kwargs.items()}
            return self.call(name, values, options)
        raise ValidationError(f"Unsupported AST node {kind}")

    def indicator(self, node: Node, offset: int, local: dict[str, Any] | None) -> Any:
        name, args = node[1], node[2]
        key = (id(node), self.index - offset)
        if key in self.indicators:
            return self.indicators[key]
        if name in ("ta.crossover", "ta.crossunder"):
            now = [self.evaluate(x, offset, local) for x in args]
            previous_values = [self.evaluate(x, offset + 1, local) for x in args]
            if None in now + previous_values:
                return False
            return (
                now[0] > now[1] and previous_values[0] <= previous_values[1]
                if name == "ta.crossover"
                else now[0] < now[1] and previous_values[0] >= previous_values[1]
            )
        length = int(self.evaluate(args[-1], offset, local))
        if not 1 <= length <= 500:
            raise ValidationError("Indicator length must be 1–500")
        if name == "ta.ema":
            if len(args) != 2:
                raise ValidationError("ta.ema requires source and length")
            current = self.evaluate(args[0], offset, local)
            previous = self.indicators.get((id(node), self.index - offset - 1))
            result = (
                current
                if previous is None or current is None
                else previous + 2 / (length + 1) * (current - previous)
            )
            self.indicators[key] = result
            return result
        if self.index - offset + 1 < length:
            return None
        if name == "ta.atr":

            def tr(back: int) -> float:
                bar = self.bars[self.index - back]
                prev = self.bars[self.index - back - 1].close if self.index - back else bar.open
                return max(bar.high - bar.low, abs(bar.high - prev), abs(bar.low - prev))

            current = tr(offset)
            previous = self.indicators.get((id(node), self.index - offset - 1))
            result = (
                (previous * (length - 1) + current) / length
                if previous is not None
                else sum(tr(offset + i) for i in range(length)) / length
            )
        else:
            source = (
                args[0] if len(args) > 1 else ("name", "high" if name == "ta.highest" else "low")
            )
            values = [self.evaluate(source, offset + i, local) for i in range(length)]
            if None in values:
                return None
            if name == "ta.highest":
                result = max(values)
            elif name == "ta.lowest":
                result = min(values)
            elif name == "ta.sma":
                result = sum(values) / length
            else:
                previous = self.indicators.get((id(node), self.index - offset - 1))
                result = (
                    values[0]
                    if previous is None
                    else previous + 2 / (length + 1) * (values[0] - previous)
                )
        self.indicators[key] = result
        return result

    def call(self, name: str, args: list[Any], kwargs: dict[str, Any]) -> Any:
        if name == "strategy":
            allowed = {
                "overlay",
                "initial_capital",
                "pyramiding",
                "margin_long",
                "margin_short",
                "slippage",
                "max_boxes_count",
                "max_lines_count",
                "max_labels_count",
                "default_qty_type",
                "default_qty_value",
                "commission_type",
                "commission_value",
                "currency",
                "process_orders_on_close",
                "calc_on_every_tick",
                "calc_on_order_fills",
                "use_bar_magnifier",
                "backtest_fill_limits_assumption",
            }
            if set(kwargs) - allowed:
                raise ValidationError(
                    f"Unsupported strategy settings: {sorted(set(kwargs) - allowed)}"
                )
            for key in (
                "pyramiding",
                "process_orders_on_close",
                "calc_on_every_tick",
                "calc_on_order_fills",
                "use_bar_magnifier",
                "backtest_fill_limits_assumption",
            ):
                if kwargs.get(key):
                    raise ValidationError(f"{key} is unsupported; use its false/zero default")
            if self.index == 0:
                for setting in (
                    "initial_capital",
                    "default_qty_value",
                    "slippage",
                    "margin_long",
                    "margin_short",
                    "commission_value",
                ):
                    value = kwargs.get(setting, 0)
                    if not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
                        raise ValidationError(f"Invalid strategy setting: {setting}")
                self.settings = kwargs
                self.cash = float(kwargs.get("initial_capital", 1000000))
                self.peak = self.cash
            return None
        if name.startswith("input."):
            return args[0] if args else kwargs["defval"]
        if name == "na":
            return args[0] is None
        if name == "nz":
            return args[0] if args[0] is not None else args[1] if len(args) > 1 else 0
        if name in ("int", "float", "bool", "str.tostring"):
            return (
                {"int": int, "float": float, "bool": bool, "str.tostring": str}[name](args[0])
                if args[0] is not None
                else None
            )
        if name.startswith("math."):
            if None in args:
                return None
            operations: dict[str, Callable[..., Any]] = {
                "math.max": max,
                "math.min": min,
                "math.abs": abs,
                "math.round": lambda x: math.floor(x + 0.5),
                "math.floor": math.floor,
                "math.ceil": math.ceil,
                "math.sqrt": math.sqrt,
            }
            return operations[name](*args)
        if name == "time":
            if len(args) < 2:
                raise ValidationError("time() requires a session")
            session = args[1]
            zone = args[2] if len(args) > 2 else "UTC"
            try:
                stamp = self.bars[self.index].timestamp.astimezone(ZoneInfo(zone))
            except ZoneInfoNotFoundError as exc:
                raise ValidationError(f"Unknown timezone {zone}") from exc
            windows, _, days = session.partition(":")
            if days and str((stamp.weekday() + 1) % 7 + 1) not in days:
                return None
            minute = stamp.hour * 60 + stamp.minute
            for window in windows.split(","):
                if not re.fullmatch(r"\d{4}-\d{4}", window):
                    raise ValidationError("Expected HHMM-HHMM session")
                start, end = window.split("-")
                a, b = int(start[:2]) * 60 + int(start[2:]), int(end[:2]) * 60 + int(end[2:])
                if a <= minute < b if a < b else minute >= a or minute < b:
                    return int(stamp.astimezone(UTC).timestamp() * 1000)
            return None
        if name.startswith("array."):
            if name == "array.from":
                return args.copy()
            count = int(args[0]) if args else 0
            if not 0 <= count <= 500:
                raise ValidationError("Array capacity exceeds 500")
            return [args[1] if len(args) > 1 else None] * count
        if "." in name and name.rsplit(".", 1)[0] in self.env:
            target, method = name.rsplit(".", 1)
            array = self.env[target]
            if not isinstance(array, list):
                raise ValidationError("Array method on non-array")
            if method == "get":
                return array[int(args[0])]
            if method == "push":
                if len(array) >= 500:
                    raise ValidationError("Array capacity exceeds 500")
                array.append(args[0])
                return None
            if method == "size":
                return len(array)
        if name == "strategy.convert_to_account":
            return args[0]
        if name == "strategy.entry":
            if len(args) > 4:
                raise ValidationError("Positional stop entries are unsupported")
            for index, key in ((2, "qty"), (3, "limit")):
                if len(args) > index:
                    if key in kwargs:
                        raise ValidationError("Duplicate entry argument")
                    kwargs[key] = args[index]
            if self.index < self.trade_start:
                return None
            key = args[0] if args else kwargs.pop("id")
            side = args[1] if len(args) > 1 else kwargs.pop("direction")
            if set(kwargs) - {"qty", "limit", "comment", "alert_message"}:
                raise ValidationError("Only market and limit entries with qty are supported")
            if side not in (-1, 1):
                raise ValidationError("Invalid entry direction")
            if self.position and self.position["side"] != side:
                raise ValidationError("Automatic reversal is unsupported; close the position first")
            if not self.position:
                self.orders[str(key)] = {
                    "side": side,
                    "signal_time": self.bars[self.index].timestamp.isoformat(),
                    "qty": kwargs.get("qty"),
                    "limit": self.round_price(kwargs.get("limit")),
                }
            return None
        if name == "strategy.exit":
            if len(args) > 2:
                raise ValidationError("Positional partial/relative exits are unsupported")
            if set(kwargs) - {"id", "from_entry", "stop", "limit", "comment", "alert_message"}:
                raise ValidationError("Only full-position absolute stop/limit exits are supported")
            if len(args) > 1:
                kwargs["from_entry"] = args[1]
            if not any(kwargs.get(k) is not None for k in ("stop", "limit")):
                raise ValidationError("Exit requires an absolute stop or limit")
            for field in ("stop", "limit"):
                if field in kwargs:
                    kwargs[field] = self.round_price(kwargs[field])
            self.exits[str(args[0] if args else kwargs.pop("id"))] = kwargs.copy()
            return None
        if name == "strategy.cancel":
            self.orders.pop(str(args[0]), None)
            self.exits.pop(str(args[0]), None)
            return None
        if name == "strategy.cancel_all":
            self.orders.clear()
            self.exits.clear()
            return None
        if name in ("strategy.close", "strategy.close_all"):
            if kwargs:
                raise ValidationError("Optional strategy.close arguments are unsupported")
            if self.position and (name == "strategy.close_all" or self.position["id"] == args[0]):
                self.position["close_next"] = True
            return None
        if name.startswith(("box.", "line.", "label.", "color.")) or name in (
            "box",
            "line",
            "label",
            "plot",
            "plotshape",
            "plotchar",
            "bgcolor",
            "barcolor",
            "hline",
            "fill",
            "alertcondition",
        ):
            # Drawings are retained in source; their IDs are inert in research.
            return 0
        raise ValidationError(f"Unsupported call: {name}")
