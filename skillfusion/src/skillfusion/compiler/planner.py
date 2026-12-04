"""Goal-directed planning: choose the smallest set of compatible skills that produces the goals.

The planner performs best-first backward chaining over artifact types:

    cost(type) = min( provided input that satisfies it,
                      min over producer skills: skill_cost + adapter_cost + sum(cost(required inputs)) )

Principles:

* Goals must be produced by a *skill* (or already be provided). Adapters only bridge a
  producer's output to a consumer's input; they never replace a requested capability.
* Missing inputs are not invented: they surface as ``missing`` leaves and become diagnostics.
* Untrusted skills are excluded unless explicitly allowed.
* Ties are broken deterministically and reported as ambiguity.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from skillfusion.adapters.registry import Adapter, AdapterRegistry
from skillfusion.contracts.types import TypeRegistry
from skillfusion.manifests.registry import Skill, SkillRegistry
from skillfusion.security.model import Trust

MISSING_COST = 100.0
# Plans built from verified/explicit contracts are preferred lexicographically: a skill whose
# contract was only *inferred* from prose is used when nothing better exists, never by accident.
INFERRED_PENALTY = 10.0
MAX_DEPTH = 8


@dataclass
class InputSpec:
    name: str
    type: str
    value: Any
    is_path: bool = False
    sensitivity: str | None = None


@dataclass
class Option:
    kind: str  # input | skill | missing
    cost: float
    type: str  # type actually delivered (before adapters)
    adapters: list[Adapter] = field(default_factory=list)
    input_name: str | None = None
    skill: Skill | None = None
    out_port: str | None = None
    bindings: dict[str, Option] = field(default_factory=dict)
    note: str = ""
    alternatives: list[tuple[str, float]] = field(default_factory=list)

    def missing(self) -> list[str]:
        if self.kind == "missing":
            return [self.type]
        out: list[str] = []
        for b in self.bindings.values():
            out.extend(b.missing())
        return out

    def skills(self) -> list[Skill]:
        out: list[Skill] = []
        if self.skill is not None:
            out.append(self.skill)
        for b in self.bindings.values():
            for s in b.skills():
                if s not in out:
                    out.append(s)
        return out


class Planner:
    def __init__(self, registry: SkillRegistry, adapters: AdapterRegistry, provided: dict[str, InputSpec],
                 relevance: dict[str, float] | None = None, allow_lossy: bool = True,
                 include_untrusted: bool = False) -> None:
        self.registry = registry
        self.types: TypeRegistry = registry.types
        self.adapters = adapters
        self.provided = provided
        self.relevance = relevance or {}
        self.allow_lossy = allow_lossy
        self.include_untrusted = include_untrusted
        self.ambiguities: list[tuple[str, list[str]]] = []
        self.excluded: list[str] = []
        self._memo: dict[tuple[str, str, bool], Option] = {}
        self._active: set[str] = set()
        self._candidates = [s for s in registry.all() if self._eligible(s)]
        self.selected: set[str] = set()
        self._chain_cache: dict[tuple[str, str], list[Adapter] | None] = {}
        self._producers_cache: dict[tuple[str, bool], list[tuple[Skill, str, str, list[Adapter]]]] = {}
        # Output-type index: most skills are irrelevant to any given need, so we never scan them.
        self._by_out_type: dict[str, list[tuple[Skill, str, str]]] = {}
        for s in self._candidates:
            for out in s.manifest.outputs:
                self._by_out_type.setdefault(out.type, []).append((s, out.name, out.type))

    def _chain(self, src: str, dst: str) -> list[Adapter] | None:
        key = (src, dst)
        if key not in self._chain_cache:
            self._chain_cache[key] = self.adapters.chain(src, dst, allow_lossy=self.allow_lossy)
        return self._chain_cache[key]

    def _producers(self, needed: str, final: bool) -> list[tuple[Skill, str, str, list[Adapter]]]:
        """Skills whose output is (or adapts to) ``needed``: (skill, port, out_type, adapter chain)."""
        key = (needed, final)
        if key in self._producers_cache:
            return self._producers_cache[key]
        out: list[tuple[Skill, str, str, list[Adapter]]] = []
        for out_type, entries in self._by_out_type.items():
            chain: list[Adapter] | None
            if self.types.is_subtype(out_type, needed):
                chain = []
            elif final:
                continue
            else:
                chain = self._chain(out_type, needed)
            if chain is None:
                continue
            out.extend((s, port, out_type, chain) for s, port, _ in entries)
        self._producers_cache[key] = out
        return out

    def _eligible(self, s: Skill) -> bool:
        if s.trust is Trust.UNTRUSTED and not self.include_untrusted:
            self.excluded.append(s.qualified_name)
            return False
        return True

    def skill_cost(self, s: Skill) -> float:
        if s.qualified_name in self.selected:
            return 0.01  # already part of the plan: reusing it is (almost) free
        c = s.manifest.cost
        if s.trust is Trust.UNVERIFIED:
            c *= 1.1
        if s.trust is Trust.UNTRUSTED:
            c *= 5.0
        if s.manifest.provenance.method == "inferred":
            c += INFERRED_PENALTY * (1.0 - s.manifest.provenance.confidence)
        rel = min(1.0, self.relevance.get(s.qualified_name, 0.0))
        return round(c * (1.0 - 0.3 * rel), 6)

    def solve_goal(self, goal: str) -> Option:
        return self._solve(goal, "goal", final=True, depth=0)[0]

    def solve_goals(self, goals: list[str], rounds: int = 3) -> dict[str, Option]:
        """Solve all goals, then re-solve with already-selected skills at marginal cost so that
        goals share intermediate steps (e.g. the slides reuse the report) instead of duplicating work."""
        plans = {g: self.solve_goal(g) for g in goals}
        for _ in range(rounds):
            chosen = {s.qualified_name for p in plans.values() for s in p.skills()}
            if chosen == self.selected:
                break
            self.selected = chosen
            self._memo.clear()
            self.ambiguities.clear()
            plans = {g: self.solve_goal(g) for g in goals}
        return plans

    def _solve(self, needed: str, port: str, final: bool, depth: int) -> tuple[Option, bool]:
        """AND-OR search memoised per (type, port, final). Returns (best option, tainted).

        A type that is already being solved higher up the recursion is treated as unavailable
        (this is how cycles are cut); results computed under such an assumption are *tainted*
        and not memoised, so every memo entry is exact. Each key is therefore solved once,
        keeping planning polynomial in the number of types and producers.
        """
        key = (needed, port, final)
        if key in self._memo:
            return self._memo[key], False
        if needed in self._active:
            return Option("missing", MISSING_COST, needed, note="cycle"), True
        self._active.add(needed)
        tainted = False
        options: list[Option] = list(self._input_options(needed, port, final))
        if depth < MAX_DEPTH:
            producers = sorted(self._producers(needed, final), key=lambda p: (self.skill_cost(p[0]),
                                                                             p[0].qualified_name))
            best_cost = min((o.cost for o in options), default=float("inf"))
            for s, out_port, out_type, chain in producers:
                own = self.skill_cost(s) + sum(a.cost for a in chain)
                if own >= best_cost and own > 0.02:
                    break  # producers are sorted by own cost: none of the rest can win (branch and bound)
                bindings: dict[str, Option] = {}
                sub_cost = 0.0
                for inp in s.manifest.inputs:
                    sub, t = self._solve(inp.type, inp.name, False, depth + 1)
                    tainted = tainted or t
                    if sub.kind == "missing" and not inp.required:
                        continue
                    bindings[inp.name] = sub
                    sub_cost += sub.cost
                cost = round(own + sub_cost, 6)
                options.append(Option("skill", cost, out_type, chain, skill=s, out_port=out_port, bindings=bindings))
                best_cost = min(best_cost, cost)
        self._active.discard(needed)
        if not options:
            opt = Option("missing", MISSING_COST, needed, note=f"no provider for {needed}")
        else:
            options.sort(key=lambda o: (o.cost, -self.relevance.get(o.skill.qualified_name, 0.0) if o.skill else 0.0,
                                        o.skill.qualified_name if o.skill else (o.input_name or "")))
            opt = options[0]
            opt.alternatives = [(_label(o), o.cost) for o in options[1:6]]
            if len(options) > 1 and opt.kind == "skill" and options[1].kind == "skill" \
                    and abs(options[1].cost - opt.cost) < 1e-9 and not opt.missing() and not options[1].missing():
                names = [_label(o) for o in options if abs(o.cost - opt.cost) < 1e-9]
                self.ambiguities.append((needed, names))
        if not tainted:
            self._memo[key] = opt
        return opt, tainted

    def _input_options(self, needed: str, port: str, final: bool) -> list[Option]:
        out: list[Option] = []
        for spec in self.provided.values():
            if self.types.is_subtype(spec.type, needed):
                out.append(Option("input", 0.0, spec.type, input_name=spec.name))
                continue
            if final:
                continue
            t = self.types.get(needed)
            # Name-binding a broad input to a narrower type is only allowed for *leaf* types that no
            # skill produces (topic, brief, source tree). Otherwise it would skip the producing step
            # (e.g. bind raw sources where a patched tree is required).
            produced = any(self.types.is_subtype(ot, needed) for ot in self._by_out_type)
            narrow_ok = (not produced and self.types.is_subtype(needed, spec.type) and t is not None and
                         (spec.name == port or spec.name in t.keywords or spec.name == needed.rsplit(".", 1)[-1]))
            if narrow_ok:
                out.append(Option("input", 0.05, needed, input_name=spec.name,
                                  note=f"input '{spec.name}' ({spec.type}) bound by name as {needed}"))
                continue
            chain = self._chain(spec.type, needed)
            if chain:
                out.append(Option("input", sum(a.cost for a in chain), spec.type, chain, input_name=spec.name))
        return out


def _label(o: Option) -> str:
    if o.kind == "skill" and o.skill:
        return o.skill.qualified_name
    if o.kind == "input":
        return f"input:{o.input_name}"
    return "missing"
