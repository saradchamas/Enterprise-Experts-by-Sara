"""Step conditions: a tiny, non-executable expression language.

    <port>[.<key>...] <op> <JSON literal>      op: == != > >= < <=
    <port>[.<key>...] is empty | not empty

Examples: ``issues.classification.auto_fixable not empty``, ``metrics.row_count >= 10``.
Conditions read the step's own inputs only. A step whose condition is false is *bypassed*
(as are the steps that depend on it); nothing is evaluated with ``eval``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

_COND = re.compile(r"^\s*([a-z][a-z0-9_]*(?:\.[A-Za-z0-9_]+)*)\s+(==|!=|>=|<=|>|<|is empty|not empty)\s*(.*)$")


class ConditionError(ValueError):
    pass


@dataclass(frozen=True)
class Condition:
    port: str
    path: tuple[str, ...]
    op: str
    literal: Any = None


def parse(text: str) -> Condition:
    m = _COND.match(text)
    if not m:
        raise ConditionError(f"cannot parse condition {text!r}")
    ref, op, rest = m.group(1), m.group(2), m.group(3).strip()
    port, *path = ref.split(".")
    if op in ("is empty", "not empty"):
        if rest:
            raise ConditionError(f"unexpected text after '{op}': {rest!r}")
        return Condition(port, tuple(path), op)
    try:
        literal = json.loads(rest)
    except ValueError as exc:
        raise ConditionError(f"right-hand side must be a JSON literal, got {rest!r}") from exc
    return Condition(port, tuple(path), op, literal)


def evaluate(text: str, inputs: dict[str, Any]) -> bool:
    c = parse(text)
    if c.port not in inputs:
        raise ConditionError(f"condition refers to unknown input port {c.port!r}")
    value: Any = inputs[c.port]
    for key in c.path:
        if isinstance(value, dict) and key in value:
            value = value[key]
        elif isinstance(value, list) and key.isdigit() and int(key) < len(value):
            value = value[int(key)]
        else:
            raise ConditionError(f"{c.port}.{'.'.join(c.path)}: no field {key!r}")
    if c.op in ("is empty", "not empty"):
        empty = value is None or (hasattr(value, "__len__") and len(value) == 0)
        return empty if c.op == "is empty" else not empty
    if c.op == "==":
        return bool(value == c.literal)
    if c.op == "!=":
        return bool(value != c.literal)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isinstance(c.literal, (int, float)):
        raise ConditionError(f"'{c.op}' needs numbers on both sides")
    return {">": value > c.literal, ">=": value >= c.literal, "<": value < c.literal,
            "<=": value <= c.literal}[c.op]
