"""JSON Schema validation helpers (Draft 2020-12)."""

from __future__ import annotations

import json
from functools import cache
from importlib import resources
from typing import Any

from jsonschema import Draft202012Validator

from skillfusion.contracts.types import TypeRegistry


@cache
def load_schema(name: str) -> dict[str, Any]:
    """Load a bundled schema such as ``capability-manifest`` or ``ir``."""
    text = resources.files("skillfusion").joinpath("schemas", f"{name}.schema.json").read_text("utf-8")
    data: dict[str, Any] = json.loads(text)
    return data


def schema_errors(instance: Any, schema: dict[str, Any], limit: int = 10) -> list[str]:
    validator = Draft202012Validator(schema)
    out: list[str] = []
    for err in sorted(validator.iter_errors(instance), key=lambda e: list(e.absolute_path)):
        path = "/".join(str(p) for p in err.absolute_path) or "<root>"
        out.append(f"{path}: {err.message}")
        if len(out) >= limit:
            break
    return out


def validate_named(instance: Any, schema_name: str) -> list[str]:
    return schema_errors(instance, load_schema(schema_name))


def validate_artifact_value(value: Any, type_name: str, types: TypeRegistry) -> list[str]:
    """Validate an in-memory JSON artifact against its type's schema (if it has one)."""
    schema = types.schema_for(type_name)
    if schema is None:
        return []
    return schema_errors(value, schema)
