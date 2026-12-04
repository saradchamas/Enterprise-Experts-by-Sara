"""Adapter registry: safe, well-understood conversions between artifact types.

An adapter declares whether it is *deterministic* and whether it is *lossy*. The compiler
only inserts deterministic adapters automatically; lossy ones are inserted only with a
warning that names exactly what is lost. Conversions that need semantic judgment are not
adapters at all - they must be skills (usually delegated to Claude).
"""

from __future__ import annotations

import dataclasses
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from skillfusion.contracts.types import TypeRegistry


class AdapterError(ValueError):
    pass


AdapterFn = Callable[[Any], Any]


@dataclass(frozen=True)
class Adapter:
    name: str
    source: str
    target: str
    fn: AdapterFn = field(compare=False, hash=False)
    deterministic: bool = True
    lossy: bool = False
    loss_note: str = ""
    preserves: tuple[str, ...] = ()
    cost: float = 0.3

    def apply(self, value: Any) -> Any:
        return self.fn(value)


class AdapterRegistry:
    def __init__(self, types: TypeRegistry) -> None:
        self.types = types
        self._adapters: dict[str, Adapter] = {}

    def register(self, adapter: Adapter) -> None:
        if adapter.source not in self.types or adapter.target not in self.types:
            raise ValueError(f"adapter {adapter.name}: unknown types {adapter.source} -> {adapter.target}")
        if adapter.name in self._adapters:
            raise ValueError(f"adapter {adapter.name!r} already registered")
        self._adapters[adapter.name] = adapter

    def apply_history(self, stats: dict[str, dict[str, float]]) -> list[str]:
        """Make adapters that failed in local history more expensive, so alternatives win ties.

        Only the planning cost changes (at most doubled); whether an adapter is lossy, and every
        security rule, are untouched."""
        changed = []
        for name, a in list(self._adapters.items()):
            rate = stats.get(name, {}).get("fail_rate", 0.0)
            if rate > 0:
                self._adapters[name] = dataclasses.replace(a, cost=round(a.cost * (1.0 + min(1.0, rate)), 4))
                changed.append(name)
        return changed

    def get(self, name: str) -> Adapter | None:
        return self._adapters.get(name)

    def all(self) -> list[Adapter]:
        return list(self._adapters.values())

    def chain(self, source: str, target: str, allow_lossy: bool = False, max_len: int = 3) -> list[Adapter] | None:
        """Shortest adapter chain from ``source`` to something that *is a* ``target``.

        An adapter is applicable to a value of type ``t`` if ``t`` is a subtype of the
        adapter's source type. Non-lossy chains are always preferred.
        """
        for lossy_ok in ([False, True] if allow_lossy else [False]):
            found = self._bfs(source, target, lossy_ok, max_len)
            if found is not None:
                return found
        return None

    def _bfs(self, source: str, target: str, lossy_ok: bool, max_len: int) -> list[Adapter] | None:
        if self.types.is_subtype(source, target):
            return []
        queue: deque[tuple[str, list[Adapter]]] = deque([(source, [])])
        seen = {source}
        while queue:
            cur, path = queue.popleft()
            if len(path) >= max_len:
                continue
            for a in sorted(self._adapters.values(), key=lambda x: (x.cost, x.name)):
                if not a.deterministic or (a.lossy and not lossy_ok):
                    continue
                if not self.types.is_subtype(cur, a.source):
                    continue
                nxt = a.target
                new_path = [*path, a]
                if self.types.is_subtype(nxt, target):
                    return new_path
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append((nxt, new_path))
        return None
