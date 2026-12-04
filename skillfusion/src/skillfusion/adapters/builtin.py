"""Builtin deterministic adapters.

Every adapter here refuses to invent information: missing required fields raise
:class:`AdapterError` instead of being filled with placeholders.
"""

from __future__ import annotations

import csv
import io
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from skillfusion.adapters.registry import Adapter, AdapterError, AdapterRegistry
from skillfusion.contracts.types import DEFAULT_TYPES, TypeRegistry


def _require(d: Any, *keys: str) -> None:
    if not isinstance(d, dict):
        raise AdapterError(f"expected a JSON object, got {type(d).__name__}")
    missing = [k for k in keys if k not in d]
    if missing:
        raise AdapterError(f"missing required fields: {missing}")


def json_to_markdown(value: Any) -> str:
    """Render any JSON value as Markdown, preserving every key and value."""
    lines: list[str] = []

    def walk(v: Any, depth: int, label: str | None) -> None:
        indent = "  " * depth
        if isinstance(v, dict):
            if label is not None:
                lines.append(f"{indent}- **{label}**:")
            for k, sub in v.items():
                walk(sub, depth + (1 if label is not None else 0), str(k))
        elif isinstance(v, list):
            if label is not None:
                lines.append(f"{indent}- **{label}**:")
            for i, sub in enumerate(v):
                walk(sub, depth + (1 if label is not None else 0), f"[{i}]")
        else:
            text = "null" if v is None else str(v)
            lines.append(f"{indent}- **{label}**: {text}" if label is not None else f"{indent}{text}")

    walk(value, 0, None)
    return "\n".join(lines) + "\n"


def csv_to_records(text: str) -> dict[str, Any]:
    """Parse CSV text into records. Numbers stay exact (strings parsed as int or Decimal->str)."""
    if not isinstance(text, str):
        raise AdapterError("CSV adapter expects text")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise AdapterError("CSV has no header row")
    columns = [c.strip() for c in reader.fieldnames]
    if len(set(columns)) != len(columns):
        raise AdapterError(f"duplicate CSV column names: {columns}")
    rows: list[dict[str, Any]] = []
    for raw in reader:
        if None in raw:
            raise AdapterError(f"row {reader.line_num} has more fields than the header")
        rows.append({k.strip(): _coerce(v) for k, v in raw.items()})
    return {"columns": columns, "rows": rows, "source_format": "text/csv"}


def _coerce(v: str | None) -> Any:
    if v is None:
        return None
    s = v.strip()
    if s == "":
        return None
    if re.fullmatch(r"[+-]?\d+", s):
        return int(s)
    if re.fullmatch(r"[+-]?(\d+\.\d*|\.\d+)", s):
        try:
            Decimal(s)
            return s  # keep exact decimal text; analysis uses Decimal
        except InvalidOperation:
            return s
    return v


def findings_to_markdown(value: Any) -> str:
    _require(value, "topic", "findings", "sources")
    src = {s["id"]: s for s in value["sources"]}
    lines = [f"# {value['topic']}", "", "## Findings", ""]
    for i, f in enumerate(value["findings"], 1):
        cites = "".join(f"[{sid}]" for sid in f["source_ids"])
        lines.append(f"{i}. {f['claim']} {cites}".rstrip())
    lines += ["", "## References", ""]
    for sid, s in src.items():
        url = f" <{s['url']}>" if s.get("url") else ""
        lines.append(f"- [{sid}] {s['title']}{url}")
    return "\n".join(lines) + "\n"


_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")


def markdown_to_outline(text: str) -> dict[str, Any]:
    """Headings become slides; list items / sentences under a heading become bullets."""
    if not isinstance(text, str):
        raise AdapterError("markdown adapter expects text")
    title = None
    slides: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for raw in text.splitlines():
        line = raw.rstrip()
        m = _HEADING.match(line)
        if m:
            level, heading = len(m.group(1)), m.group(2).strip()
            if level == 1 and title is None:
                title = heading
                continue
            current = {"title": heading, "bullets": []}
            slides.append(current)
            continue
        item = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", line).strip()
        if item and current is not None:
            current["bullets"].append(item)
    if title is None:
        raise AdapterError("markdown has no level-1 title; refusing to invent one")
    if not slides:
        raise AdapterError("markdown has no sections to turn into slides")
    return {"title": title, "slides": slides}


def records_to_markdown(value: Any) -> str:
    _require(value, "columns", "rows")
    cols = value["columns"]
    out = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    for r in value["rows"]:
        out.append("| " + " | ".join("" if r.get(c) is None else str(r.get(c)) for c in cols) + " |")
    return "\n".join(out) + "\n"


def default_adapters(types: TypeRegistry | None = None) -> AdapterRegistry:
    reg = AdapterRegistry(types or DEFAULT_TYPES)
    reg.register(Adapter("csv-to-records", "text.csv", "table.records", csv_to_records,
                         preserves=("all columns", "all rows", "exact numeric text")))
    reg.register(Adapter("findings-to-markdown", "research.findings.validated", "document.markdown",
                         findings_to_markdown, preserves=("claims", "citations", "references")))
    reg.register(Adapter("markdown-to-outline", "document.markdown", "presentation.outline",
                         markdown_to_outline, lossy=True,
                         loss_note="paragraph prose is condensed to bullet lines; inline formatting kept",
                         preserves=("title", "section headings", "list items", "citation markers")))
    reg.register(Adapter("records-to-markdown", "table.records", "document.markdown", records_to_markdown,
                         preserves=("all columns", "all rows")))
    reg.register(Adapter("json-to-markdown", "application.json", "text.markdown", json_to_markdown,
                         cost=0.8, preserves=("every key", "every value")))
    return reg
