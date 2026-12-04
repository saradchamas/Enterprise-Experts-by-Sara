"""Registry of deterministic executors.

Manifests can only *name* an executor (``builtin:<name>``); they can never supply a
command line. The permissions an executor needs are declared here, in code, and are
unioned with the manifest's claims so a manifest cannot understate what a step does.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from skillfusion.security.policy import Policy


class StepError(RuntimeError):
    """A step failed in a way that is *not* safe to retry."""


class TransientStepError(StepError):
    """A step failed in a way that may succeed on retry (only retried if the node is retry-safe)."""


@dataclass
class ExecContext:
    node_id: str
    inputs: dict[str, Any]
    params: dict[str, Any]
    sandbox: Path
    run_dir: Path
    policy: Policy
    cancel: threading.Event
    attempt: int = 1
    events: list[dict[str, Any]] = field(default_factory=list)
    timeout_s: float = 300.0

    def log(self, message: str, **data: Any) -> None:
        self.events.append({"message": message, **data})

    def check_cancel(self) -> None:
        if self.cancel.is_set():
            raise StepError("cancelled")


ExecFn = Callable[[ExecContext], dict[str, Any]]


@dataclass(frozen=True)
class ExecutorSpec:
    name: str
    fn: ExecFn = field(compare=False, hash=False)
    permissions: tuple[str, ...] = ()
    description: str = ""
    mock: bool = False  # True when the executor stands in for a model-driven step (tests/demos)


class ExecutorRegistry:
    def __init__(self) -> None:
        self._specs: dict[str, ExecutorSpec] = {}

    def register(self, spec: ExecutorSpec) -> None:
        if spec.name in self._specs:
            raise ValueError(f"executor {spec.name!r} already registered")
        self._specs[spec.name] = spec

    def get(self, ref: str) -> ExecutorSpec | None:
        name = ref.split(":", 1)[1] if ref.startswith("builtin:") else ref
        return self._specs.get(name)

    def names(self) -> list[str]:
        return sorted(self._specs)


_DEFAULT: ExecutorRegistry | None = None


def default_executors() -> ExecutorRegistry:
    global _DEFAULT
    if _DEFAULT is None:
        from skillfusion.runtime import builtin_executors

        reg = ExecutorRegistry()
        builtin_executors.register_all(reg)
        _DEFAULT = reg
    return _DEFAULT
