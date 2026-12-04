"""Structured diagnostics shared by every SkillFusion stage.

Diagnostic codes are stable identifiers so that tooling can match on them:

* ``SF1xx`` discovery and metadata
* ``SF2xx`` contracts and types
* ``SF3xx`` compiler / planning
* ``SF4xx`` security and policy
* ``SF5xx`` runtime
* ``SF6xx`` validation
* ``SF7xx`` generation / export
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Severity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass(frozen=True)
class Diagnostic:
    code: str
    severity: Severity
    message: str
    location: str | None = None
    hint: str | None = None
    data: dict[str, Any] = field(default_factory=dict, compare=False, hash=False)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "code": self.code,
            "severity": self.severity.value,
            "message": self.message,
        }
        if self.location:
            out["location"] = self.location
        if self.hint:
            out["hint"] = self.hint
        if self.data:
            out["data"] = self.data
        return out

    def render(self) -> str:
        loc = f" [{self.location}]" if self.location else ""
        hint = f"\n    hint: {self.hint}" if self.hint else ""
        return f"{self.severity.value.upper():7} {self.code}{loc}: {self.message}{hint}"


def error(code: str, message: str, location: str | None = None, hint: str | None = None,
          **data: Any) -> Diagnostic:
    return Diagnostic(code, Severity.ERROR, message, location, hint, dict(data))


def warning(code: str, message: str, location: str | None = None, hint: str | None = None,
            **data: Any) -> Diagnostic:
    return Diagnostic(code, Severity.WARNING, message, location, hint, dict(data))


def info(code: str, message: str, location: str | None = None, hint: str | None = None,
         **data: Any) -> Diagnostic:
    return Diagnostic(code, Severity.INFO, message, location, hint, dict(data))


def has_errors(diags: Iterable[Diagnostic]) -> bool:
    return any(d.severity is Severity.ERROR for d in diags)


def errors_only(diags: Iterable[Diagnostic]) -> list[Diagnostic]:
    return [d for d in diags if d.severity is Severity.ERROR]
