"""A deliberately small Pine AST with strict, line-numbered compatibility errors."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Any

from atos.errors import ValidationError
from atos.research.pine.indicators import NAMES

TOKEN = re.compile(
    r'\s*("(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*|:=|=>|==|!=|>=|<=|[+*/%<>?:=(),\[\]-])'
)
PRECEDENCE = {
    "or": 1,
    "and": 2,
    "==": 3,
    "!=": 3,
    ">": 4,
    "<": 4,
    ">=": 4,
    "<=": 4,
    "+": 5,
    "-": 5,
    "*": 6,
    "/": 6,
    "%": 6,
}
VISUAL = ("box.", "line.", "label.", "color.")
CALLS = {
    "strategy",
    "strategy.entry",
    "strategy.exit",
    "strategy.cancel",
    "strategy.cancel_all",
    "strategy.close",
    "strategy.close_all",
    "strategy.convert_to_account",
    "na",
    "nz",
    "math.max",
    "math.min",
    "math.abs",
    "math.round",
    "math.floor",
    "math.ceil",
    "math.sqrt",
    "time",
    "str.tostring",
    "int",
    "float",
    "bool",
    "box",
    "line",
    "label",
    "array.from",
    "array.new",
    "array.new_float",
    "array.new_int",
    "input.int",
    "input.float",
    "input.bool",
    "input.string",
    "input.session",
    "input.color",
    "ta.sma",
    "ta.ema",
    "ta.highest",
    "ta.lowest",
    "ta.crossover",
    "ta.crossunder",
    "ta.atr",
    "plot",
    "plotshape",
    "plotchar",
    "bgcolor",
    "barcolor",
    "hline",
    "fill",
    "alertcondition",
}
CALLS |= NAMES
CONSTANTS = {
    "strategy.long",
    "strategy.short",
    "strategy.fixed",
    "strategy.percent_of_equity",
    "strategy.cash",
    "strategy.commission.percent",
    "strategy.commission.cash_per_order",
    "barstate.isconfirmed",
    "barstate.isfirst",
    "barstate.islast",
    "barstate.ishistory",
    "syminfo.mintick",
    "syminfo.pointvalue",
    "timeframe.period",
    "strategy.position_size",
    "strategy.position_avg_price",
    "strategy.equity",
    "strategy.closedtrades",
    "strategy.opentrades",
    "strategy.initial_capital",
}
Node = Any


class Expression:
    def __init__(self, text: str):
        self.tokens: list[str] = []
        pos = 0
        while pos < len(text.rstrip()):
            match = TOKEN.match(text, pos)
            if not match:
                raise ValidationError(f"Unsupported expression near {text[pos : pos + 35]!r}")
            self.tokens.append(match[1])
            pos = match.end()
        if len(self.tokens) > 400:
            raise ValidationError("Expression exceeds 400 tokens")
        if sum(t in ("(", "[", "?", "not") for t in self.tokens) > 60:
            raise ValidationError("Expression nesting budget exceeded")
        self.index = 0

    def peek(self) -> str:
        return self.tokens[self.index] if self.index < len(self.tokens) else ""

    def pop(self, expected: str | None = None) -> str:
        value = self.peek()
        if not value or (expected is not None and value != expected):
            raise ValidationError(f"Expected {expected or 'expression'}, found {value!r}")
        self.index += 1
        return value

    def parse(self, minimum: int = 0) -> Node:
        left: Any
        token = self.pop()
        if token in ("not", "-", "+"):
            left = ("unary", token, self.parse(7))
        elif token == "(":
            left = self.parse()
            self.pop(")")
        elif token == "[":
            items = []
            while self.peek() != "]":
                items.append(self.parse())
                if self.peek() != ",":
                    break
                self.pop(",")
            self.pop("]")
            left = ("list", items)
        elif token.startswith(('"', "'")):
            left = ("literal", ast.literal_eval(token))
        elif re.fullmatch(r"\d.*", token):
            left = ("literal", float(token) if any(c in token for c in ".eE") else int(token))
        elif token in ("true", "false", "na") and self.peek() != "(":
            left = ("literal", {"true": True, "false": False, "na": None}[token])
        elif re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", token):
            # Pine generic constructors: array.new<line>().
            if token == "array.new" and self.peek() == "<":
                self.pop("<")
                self.pop()
                self.pop(">")
            left = ("name", token)
        else:
            raise ValidationError(f"Unexpected token {token!r}")
        while self.peek() in ("(", "["):
            if self.pop() == "[":
                index = self.parse()
                self.pop("]")
                left = ("history", left, index)
            else:
                if left[0] != "name":
                    raise ValidationError("Only named Pine functions can be called")
                args, kwargs = [], {}
                while self.peek() != ")":
                    if self.index + 1 < len(self.tokens) and self.tokens[self.index + 1] == "=":
                        key = self.pop()
                        self.pop("=")
                        kwargs[key] = self.parse()
                    else:
                        args.append(self.parse())
                    if self.peek() != ",":
                        break
                    self.pop(",")
                self.pop(")")
                left = ("call", left[1], args, kwargs)
        while self.peek() in PRECEDENCE and PRECEDENCE[self.peek()] >= minimum:
            operator = self.pop()
            left = ("binary", operator, left, self.parse(PRECEDENCE[operator] + 1))
        if minimum == 0 and self.peek() == "?":
            self.pop("?")
            yes = self.parse()
            self.pop(":")
            left = ("ternary", left, yes, self.parse())
        return left


def expression(text: str) -> Node:
    parser = Expression(text)
    node = parser.parse()
    if parser.peek():
        raise ValidationError(f"Unexpected token {parser.peek()!r}")
    return node


@dataclass
class Statement:
    line: int
    kind: str
    name: str = ""
    value: Node = None
    persistent: bool = False
    body: list[Statement] = field(default_factory=list)
    otherwise: list[Statement] = field(default_factory=list)


@dataclass
class Program:
    source: str
    statements: list[Statement]
    functions: dict[str, tuple[list[str], Node]]
    inputs: list[dict[str, Any]]


def logical_lines(source: str) -> list[tuple[int, int, str]]:
    result = []
    pending = ""
    depth = 0
    start, indent = 0, 0
    for number, raw in enumerate(source.splitlines(), 1):
        if "\t" in raw:
            raise ValidationError(f"Line {number}: use spaces instead of tabs")
        # Strip comments without damaging quoted URLs or strings.
        clean = re.sub(
            r'("(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\')|//.*', lambda m: m[1] or "", raw
        ).rstrip()
        if not clean.strip():
            continue
        if not pending:
            start, indent = number, len(clean) - len(clean.lstrip())
        pending += (" " if pending else "") + clean.strip()
        unquoted = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', "", clean)
        depth += sum(unquoted.count(c) for c in "([") - sum(unquoted.count(c) for c in ")]")
        if depth < 0:
            raise ValidationError(f"Line {number}: unbalanced parentheses")
        if depth == 0:
            result.append((start, indent, pending))
            pending = ""
    if pending:
        raise ValidationError("Unclosed expression")
    return result


def compile_pine(source: str) -> Program:
    if len(source) > 60000:
        raise ValidationError("Pine source exceeds 60,000 characters")
    if not re.search(r"^\s*//@version=6\s*$", source, re.M):
        raise ValidationError("This runtime requires //@version=6")
    lines = logical_lines(source)
    functions: dict[str, tuple[list[str], Node]] = {}
    inputs: list[dict[str, Any]] = []

    def block(index: int, indent: int, single: bool = False) -> tuple[list[Statement], int]:
        statements = []
        while index < len(lines):
            number, level, text = lines[index]
            if level < indent:
                break
            if level > 128:
                raise ValidationError(f"Line {number}: nesting exceeds 128 spaces")
            if level != indent:
                raise ValidationError(f"Line {number}: unexpected indentation")
            if text == "else" or text.startswith("else if "):
                break
            try:
                if "=>" in text:
                    match = re.fullmatch(r"(\w+)\((.*?)\)\s*=>\s*(.+)", text)
                    if not match or indent:
                        raise ValidationError(
                            "Only single-expression top-level functions are supported"
                        )
                    functions[match[1]] = (
                        [p.strip().split()[-1] for p in match[2].split(",") if p.strip()],
                        expression(match[3]),
                    )
                    index += 1
                    continue
                if text.startswith("if "):
                    statement = Statement(number, "if", value=expression(text[3:]))
                elif text.startswith("for "):
                    match = re.fullmatch(r"for (\w+) = (.+?) to (.+)", text)
                    if not match:
                        raise ValidationError(
                            "Only bounded for i = start to end loops are supported"
                        )
                    statement = Statement(
                        number, "for", match[1], (expression(match[2]), expression(match[3]))
                    )
                else:
                    match = re.fullmatch(
                        r"(?:(var)\s+)?(?:(?:int|float|bool|string|color|box|line|label|array<\w+>)\s+)?(\w+)\s*(:=|=)\s*(.+)",
                        text,
                    )
                    if match:
                        statement = Statement(
                            number, "assign", match[2], expression(match[4]), bool(match[1])
                        )
                        if statement.value[0] == "call" and statement.value[1].startswith("input."):
                            args, kwargs = statement.value[2:]
                            default = args[0] if args else kwargs.get("defval")
                            if (
                                default is not None
                                and default[0] == "name"
                                and default[1].startswith("color.")
                            ):
                                default = ("literal", default[1])
                            if (
                                default is not None
                                and default[0] == "unary"
                                and default[1] in ("-", "+")
                                and default[2][0] == "literal"
                            ):
                                default = (
                                    "literal",
                                    -default[2][1] if default[1] == "-" else default[2][1],
                                )
                            if default is None or default[0] != "literal":
                                raise ValidationError("Input defaults must be literal values")
                            inputs.append(
                                {
                                    "name": statement.name,
                                    "kind": statement.value[1][6:],
                                    "default": default[1],
                                    "title": args[1][1]
                                    if len(args) > 1 and args[1][0] == "literal"
                                    else statement.name,
                                    "line": number,
                                    **{
                                        k: v[1]
                                        for k, v in kwargs.items()
                                        if k in ("minval", "maxval", "step") and v[0] == "literal"
                                    },
                                }
                            )
                    else:
                        statement = Statement(number, "expression", value=expression(text))
                statements.append(statement)
                index += 1
                if statement.kind in ("if", "for"):
                    if index >= len(lines) or lines[index][1] <= level:
                        raise ValidationError("Expected an indented body")
                    statement.body, index = block(index, lines[index][1])
                    if statement.kind == "if" and index < len(lines) and lines[index][1] == level:
                        if lines[index][2] == "else":
                            index += 1
                            if index >= len(lines) or lines[index][1] <= level:
                                raise ValidationError("Expected an else body")
                            statement.otherwise, index = block(index, lines[index][1])
                        elif lines[index][2].startswith("else if "):
                            n, lev, txt = lines[index]
                            lines[index] = (n, lev, txt[5:])
                            statement.otherwise, index = block(index, level, single=True)
                if single:
                    break
            except ValidationError as exc:
                raise ValidationError(f"Line {number}: {exc}") from exc
        return statements, index

    statements, consumed = block(0, 0)
    if consumed != len(lines):
        raise ValidationError(f"Line {lines[consumed][0]}: unmatched else")
    if (
        not statements
        or statements[0].kind != "expression"
        or statements[0].value[:2] != ("call", "strategy")
    ):
        raise ValidationError("Expected a strategy() declaration first")
    program = Program(source, statements, functions, inputs)

    def validate(node: Node) -> None:
        if not isinstance(node, tuple):
            return
        if node[0] == "call":
            name = node[1]
            method = name.rsplit(".", 1)[-1]
            if (
                name not in CALLS
                and name not in functions
                and not name.startswith(VISUAL)
                and method not in ("get", "push", "size")
            ):
                raise ValidationError(f"Unsupported Pine function: {name}")
            for item in [*node[2], *node[3].values()]:
                validate(item)
        elif (
            node[0] == "name"
            and "." in node[1]
            and node[1] not in CONSTANTS
            and not node[1].startswith(("color.", "line.style_", "label.style_", "size."))
        ):
            raise ValidationError(f"Unsupported Pine value: {node[1]}")
        else:
            for child in node[1:]:
                if isinstance(child, list):
                    for item in child:
                        validate(item)
                else:
                    validate(child)

    def walk(items: list[Statement]) -> None:
        for item in items:
            try:
                if item.kind == "for":
                    for bound in item.value:
                        validate(bound)
                else:
                    validate(item.value)
                walk(item.body)
                walk(item.otherwise)
            except ValidationError as exc:
                raise ValidationError(f"Line {item.line}: {exc}") from exc

    walk(statements)
    for _, body in functions.values():
        validate(body)
    # Track drawing-derived values through assignments and branch controls.
    # Returning zero for a drawing ID must never silently change a trading decision.
    dependencies: dict[str, set[str]] = {}
    financial: list[tuple[int, set[str]]] = []
    visual_marker = "__drawing_value__"

    def refs(node: Node) -> set[str]:
        if not isinstance(node, tuple):
            return set()
        if node[0] == "name":
            return {node[1]}
        if node[0] == "literal":
            return set()
        if node[0] == "call":
            name = node[1]
            result = (
                {visual_marker}
                if name.startswith(VISUAL) or name in ("box", "line", "label")
                else set()
            )
            if name.rsplit(".", 1)[-1] in ("get", "push", "size"):
                result.add(name.rsplit(".", 1)[0])
            if name in functions:
                parameters, body = functions[name]
                # Function dependencies are checked separately; reject recursive definitions.
                result |= refs_function(name, set()) - set(parameters)
            for value in [*node[2], *node[3].values()]:
                result |= refs(value)
            return result
        result = set()
        for value in node[1:]:
            for child in value if isinstance(value, list) else [value]:
                result |= refs(child)
        return result

    def refs_function(name: str, stack: set[str]) -> set[str]:
        if name in stack:
            raise ValidationError("Recursive Pine functions are unsupported")

        def scan(node: Node) -> set[str]:
            if not isinstance(node, tuple):
                return set()
            if node[0] == "name":
                return {node[1]}
            if node[0] == "call":
                if node[1].startswith(("strategy.", *VISUAL)):
                    raise ValidationError("User functions must be pure numeric/session expressions")
                result = refs_function(node[1], stack | {name}) if node[1] in functions else set()
                for child in [*node[2], *node[3].values()]:
                    result |= scan(child)
                return result
            result = set()
            for value in node[1:]:
                for child in value if isinstance(value, list) else [value]:
                    result |= scan(child)
            return result

        return scan(functions[name][1])

    def collect(items: list[Statement], control: set[str]) -> None:
        for item in items:
            values = item.value if item.kind == "for" else [item.value]
            used = set().union(*(refs(value) for value in values))
            if item.kind == "assign":
                dependencies.setdefault(item.name, set()).update(used | control)
            if (
                item.kind == "expression"
                and item.value[0] == "call"
                and item.value[1].startswith("strategy.")
            ):
                financial.append((item.line, used | control))
            collect(item.body, control | used if item.kind in ("if", "for") else control)
            collect(item.otherwise, control | used)

    collect(statements, set())
    tainted = {visual_marker}
    for _ in range(len(dependencies) + 1):
        tainted |= {name for name, used in dependencies.items() if used & tainted}
    for line, used in financial:
        if used & tainted:
            raise ValidationError(f"Line {line}: drawing-derived trading logic is unsupported")
    return program
