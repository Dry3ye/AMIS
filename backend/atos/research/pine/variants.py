"""Reviewable Pine edits, source diffs and conservative position-sizing invariants."""

from __future__ import annotations

import difflib
import hashlib
import json
import re
from collections.abc import Iterator
from typing import Any

from atos.errors import ValidationError
from atos.research.pine.language import Program, Statement, compile_pine, logical_lines

SIZING = re.compile(r"risk|qty|quantity|capital|leverage|size|contracts|units", re.I)


def walk(statements: list[Statement]) -> Iterator[Statement]:
    for statement in statements:
        yield statement
        yield from walk(statement.body)
        yield from walk(statement.otherwise)


def names(node: Any) -> set[str]:
    if not isinstance(node, tuple):
        return set()
    if node[0] == "name":
        return {node[1]}
    result: set[str] = set()
    values = [*node[2], *node[3].values()] if node[0] == "call" else node[1:]
    for value in values:
        for child in value if isinstance(value, list) else [value]:
            result |= names(child)
    return result


def functions_used(node: Any) -> set[str]:
    if not isinstance(node, tuple):
        return set()
    result = {str(node[1])} if node[0] == "call" else set()
    values = [*node[2], *node[3].values()] if node[0] == "call" else node[1:]
    for value in values:
        for child in value if isinstance(value, list) else [value]:
            result |= functions_used(child)
    return result


def safety(program: Program) -> dict[str, Any]:
    assignments: dict[str, list[Any]] = {}
    quantities = []
    required: set[str] = set()
    for statement in walk(program.statements):
        if statement.kind == "assign":
            assignments.setdefault(statement.name, []).append(statement.value)
            if SIZING.search(statement.name):
                required.add(statement.name)
        value = statement.value
        if statement.kind == "expression" and value[0] == "call" and value[1] == "strategy.entry":
            quantity = value[3].get("qty", value[2][2] if len(value[2]) > 2 else None)
            quantities.append(quantity)
            required |= names(quantity)
    for spec in program.inputs:
        if SIZING.search(spec["name"] + " " + spec.get("title", "")):
            required.add(spec["name"])
    required_functions = set().union(*(functions_used(q) for q in quantities))
    for _ in range(len(assignments) + len(program.functions) + 1):
        expressions = [v for key in list(required) for v in assignments.get(key, [])]
        expressions.extend(
            program.functions[f][1] for f in list(required_functions) if f in program.functions
        )
        required |= set().union(*(names(v) for v in expressions))
        required_functions |= set().union(*(functions_used(v) for v in expressions))
    return {
        "declaration": program.statements[0].value,
        "quantities": quantities,
        "sizing_functions": {
            f: program.functions[f] for f in sorted(required_functions) if f in program.functions
        },
        "sizing_dependencies": {k: assignments[k] for k in sorted(required) if k in assignments},
    }


def validate_change(original: str, changed: str) -> Program:
    before, after = compile_pine(original), compile_pine(changed)
    if safety(before) != safety(after):
        raise ValidationError(
            "A rule edit changed strategy execution settings or position-sizing "
            "dependencies. Keep sizing and declaration fixed; tune non-sizing "
            "inputs separately."
        )
    return after


def describe(
    original: str, source: str, label: str, hypothesis: str, origin: str
) -> dict[str, Any]:
    validate_change(original, source)
    return {
        "label": label,
        "hypothesis": hypothesis,
        "origin": origin,
        "source": source,
        "sha256": hashlib.sha256(source.encode()).hexdigest(),
        "parent_hash": hashlib.sha256(original.encode()).hexdigest(),
        "diff": "".join(
            difflib.unified_diff(
                original.splitlines(keepends=True),
                source.splitlines(keepends=True),
                fromfile="original.pine",
                tofile="candidate.pine",
            )
        ),
    }


def render(node: Any) -> str:
    kind = node[0]
    if kind == "literal":
        value = node[1]
        return (
            "na"
            if value is None
            else "true"
            if value is True
            else "false"
            if value is False
            else json.dumps(value)
        )
    if kind == "name":
        return str(node[1])
    if kind == "unary":
        return "(" + str(node[1]) + " " + render(node[2]) + ")"
    if kind == "binary":
        return "(" + render(node[2]) + " " + str(node[1]) + " " + render(node[3]) + ")"
    if kind == "ternary":
        return "(" + render(node[1]) + " ? " + render(node[2]) + " : " + render(node[3]) + ")"
    if kind == "history":
        return render(node[1]) + "[" + render(node[2]) + "]"
    if kind == "call":
        return (
            str(node[1])
            + "("
            + ", ".join(
                [*(render(n) for n in node[2]), *(k + "=" + render(v) for k, v in node[3].items())]
            )
            + ")"
        )
    raise ValidationError("Cannot render this entry direction")


def guard_variant(original: str, mode: str) -> dict[str, Any]:
    program = compile_pine(original)
    logical = logical_lines(original)
    positions = {
        line: (
            indent,
            text,
            logical[i + 1][0] - 1 if i + 1 < len(logical) else len(original.splitlines()),
        )
        for i, (line, indent, text) in enumerate(logical)
    }
    prefix = "amis_" + hashlib.sha256(original.encode()).hexdigest()[:8]
    if re.search(rf"\b{prefix}_", original):
        raise ValidationError("Reserved research variable prefix already exists")
    if mode == "trend":
        assignment = f"{prefix}_context = ta.ema(close, 50)\n"

        def test(side: str) -> str:
            return (
                f"not na({prefix}_context) and (({side}) == strategy.long ? "
                f"close > {prefix}_context : close < {prefix}_context)"
            )

        hypothesis = "Entry alignment with EMA(50) may reduce countertrend setups."
    elif mode == "momentum":
        assignment = f"{prefix}_context = ta.rsi(close, 14)\n"

        def test(side: str) -> str:
            return (
                f"not na({prefix}_context) and (({side}) == strategy.long ? "
                f"{prefix}_context > 50 : {prefix}_context < 50)"
            )

        hypothesis = "RSI(14) direction agreement may filter weak setups."
    elif mode == "candle":
        assignment = ""

        def test(side: str) -> str:
            return f"(({side}) == strategy.long ? close > open : close < open)"

        hypothesis = "Requiring a directionally agreeing decision candle may reduce failed entries."
    else:
        raise ValidationError("Unknown built-in rule variation")
    lines = original.splitlines(keepends=True)
    entries = [
        s
        for s in walk(program.statements)
        if s.kind == "expression" and s.value[:2] == ("call", "strategy.entry")
    ]
    if not entries:
        raise ValidationError("No directly executable strategy.entry calls found")
    for statement in sorted(entries, key=lambda s: s.line, reverse=True):
        indent, _, end = positions[statement.line]
        call = statement.value
        side = call[2][1] if len(call[2]) > 1 else call[3].get("direction")
        if side is None:
            raise ValidationError("Entry direction must be explicit")
        fragment = lines[statement.line - 1 : end]
        lines[statement.line - 1 : end] = [
            " " * indent + "if " + test(render(side)) + "\n",
            *("    " + line if line.strip() else line for line in fragment),
        ]
    insert = logical[1][0] - 1 if len(logical) > 1 else len(lines)
    lines.insert(insert, assignment)
    return describe(original, "".join(lines), mode.title() + " entry filter", hypothesis, "builtin")


def apply_edits(
    original: str, edits: list[dict[str, str]], label: str, hypothesis: str, origin: str
) -> dict[str, Any]:
    source = original
    if not 1 <= len(edits) <= 8:
        raise ValidationError("Use 1–8 exact source edits")
    for edit in edits:
        find, replacement = edit.get("find", ""), edit.get("replace", "")
        if not find or source.count(find) != 1:
            raise ValidationError("Each edit must match exactly one current source fragment")
        source = source.replace(find, replacement, 1)
    if source == original:
        raise ValidationError("Proposal did not change the source")
    return describe(original, source, label, hypothesis, origin)
