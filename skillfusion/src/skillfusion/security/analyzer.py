"""Whole-workflow permission and information-flow analysis.

Permissions are judged per node *and* across the graph:

* every node permission is mapped to allow / approve / deny by the :class:`Policy`
* unknown permission kinds are denied for deterministic steps (default-deny) and require
  approval for Claude-delegated steps (Claude Code's own permission prompts still apply)
* untrusted skills may never run executable actions
* sensitivity labels are propagated along edges; when data reaches an egress sink
  (network, external API, disclosure, deploy) the egress rule for its label applies.
  This catches "skill A reads confidential files, skill B posts to a webhook" even though
  neither skill is dangerous on its own.

Approvals are opaque tokens (``approve:<node>``, ``flow:<origin>-><sink>``) given
explicitly by the user (``--approve``). Analysis never grants anything by itself and
history never changes policy.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from skillfusion.compiler.ir import Workflow
from skillfusion.diagnostics import Diagnostic, error, info, warning
from skillfusion.security.model import (
    EGRESS_KINDS,
    EXECUTABLE_KINDS,
    KNOWN_KINDS,
    Sensitivity,
    split_permission,
)
from skillfusion.security.policy import Decision, Policy


@dataclass
class ApprovalRequirement:
    token: str
    kind: str  # node | flow
    node: str
    reasons: list[str]
    satisfied: bool = False
    approvable: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {"token": self.token, "kind": self.kind, "node": self.node, "reasons": self.reasons,
                "satisfied": self.satisfied, "approvable": self.approvable}


@dataclass
class SecurityReport:
    diagnostics: list[Diagnostic] = field(default_factory=list)
    approvals: list[ApprovalRequirement] = field(default_factory=list)
    labels: dict[str, str] = field(default_factory=dict)  # node -> sensitivity of its outputs
    permission_summary: dict[str, list[str]] = field(default_factory=dict)
    denied: bool = False

    @property
    def blocked(self) -> bool:
        """Execution may not start: a deny decision or an unsatisfied flow approval."""
        return self.denied or any(a.kind == "flow" and not a.satisfied for a in self.approvals)

    @property
    def pending_node_approvals(self) -> list[ApprovalRequirement]:
        return [a for a in self.approvals if a.kind == "node" and not a.satisfied]

    def to_dict(self) -> dict[str, Any]:
        return {"blocked": self.blocked, "denied": self.denied,
                "approvals": [a.to_dict() for a in self.approvals], "labels": self.labels,
                "permissions": self.permission_summary,
                "diagnostics": [d.to_dict() for d in self.diagnostics]}


def analyze(wf: Workflow, policy: Policy, approvals: set[str] | None = None) -> SecurityReport:
    approvals = approvals or set()
    rep = SecurityReport()
    for n in wf.nodes:
        if n.kind not in ("skill", "adapter"):
            continue
        rep.permission_summary[n.id] = list(n.permissions)
        if n.kind == "adapter" and n.permissions:
            rep.denied = True
            rep.diagnostics.append(error("SF400", "adapters must not hold permissions (composition may not "
                                                  "escalate privileges)", n.id))
        deterministic = (n.executor or "").startswith("builtin:")
        reasons: list[str] = []
        for perm in n.permissions:
            kind, scope = split_permission(perm)
            if kind not in KNOWN_KINDS:
                if deterministic:
                    rep.denied = True
                    rep.diagnostics.append(error("SF401", f"unknown permission {perm!r} on a deterministic step "
                                                          "is denied by default", n.id))
                else:
                    reasons.append(f"unknown permission {perm!r} (Claude Code will also prompt)")
                continue
            if n.trust == "untrusted" and kind in EXECUTABLE_KINDS:
                dec = policy.untrusted_skill_executable
                if dec is Decision.DENY:
                    rep.denied = True
                    rep.diagnostics.append(error("SF402", f"untrusted skill may not perform {perm!r}", n.id,
                                                 "Review the skill and add it to trusted_skills."))
                    continue
            dec = policy.decide(perm)
            if kind == "shell_exec" and scope == "sandbox" and deterministic and n.trust == "trusted":
                dec = policy.trusted_sandbox_shell
            if dec is Decision.DENY:
                rep.denied = True
                rep.diagnostics.append(error("SF403", f"permission {perm!r} is denied by policy", n.id))
            elif dec is Decision.APPROVE:
                reasons.append(f"permission {perm!r} requires approval")
        if reasons:
            tok = f"approve:{n.id}"
            req = ApprovalRequirement(tok, "node", n.id, reasons, satisfied=tok in approvals)
            rep.approvals.append(req)
            sev = info if req.satisfied else warning
            rep.diagnostics.append(sev("SF404", ("approved: " if req.satisfied else "approval required: ")
                                       + "; ".join(reasons), n.id, f"pass --approve {tok}" if not req.satisfied
                                       else None))
    _flow_analysis(wf, policy, approvals, rep)
    return rep


def _egress_kinds(perms: list[str]) -> list[str]:
    out = set()
    for p in perms:
        kind, scope = split_permission(p)
        if kind in EGRESS_KINDS:
            out.add(kind)
        elif kind == "shell_exec" and scope != "sandbox":
            out.add("shell_exec")  # an unrestricted shell can send data anywhere
    return sorted(out)


def _flow_analysis(wf: Workflow, policy: Policy, approvals: set[str], rep: SecurityReport) -> None:
    """Propagate the set of (origin -> level) labels. Every sensitive origin reaching a sink needs
    its own token, so approving one flow never silently covers another."""
    order = topo_order(wf)
    if order is None:
        return  # cycles are reported by the compiler
    labels: dict[str, dict[str, Sensitivity]] = {}
    for nid in order:
        n = wf.node(nid)
        if n.kind == "approval":
            labels[nid] = {}
            continue
        if n.kind == "input":
            labels[nid] = {nid: Sensitivity.parse(n.sensitivity, Sensitivity.INTERNAL)}
            continue
        merged: dict[str, Sensitivity] = {}
        for e in wf.incoming(nid):
            for o, lv in labels.get(e.source_node, {}).items():
                if o not in merged or lv.rank > merged[o].rank:
                    merged[o] = lv
        has_input = bool(wf.incoming(nid))
        if n.output_sensitivity:
            # A step that classifies its own output becomes the origin for everything at or below that
            # level; strictly more sensitive upstream origins keep their own labels.
            own = Sensitivity.parse(n.output_sensitivity)
            merged = {o: lv for o, lv in merged.items() if lv.rank > own.rank}
            merged[nid] = own
        labels[nid] = merged
        egress = _egress_kinds(n.permissions)
        if not egress or not has_input:
            continue
        for origin, lv in sorted(merged.items()):
            if origin == nid:
                continue
            dec = policy.egress.get(lv.value, Decision.APPROVE)
            if dec is Decision.ALLOW:
                continue
            tok = f"flow:{origin}->{nid}"
            reason = (f"{lv.value} data originating at '{origin}' would leave the session via {egress} at '{nid}'")
            if dec is Decision.DENY:
                rep.denied = True
                rep.approvals.append(ApprovalRequirement(tok, "flow", nid, [reason], False, approvable=False))
                rep.diagnostics.append(error("SF410", "unsafe information flow denied by policy: " + reason, nid,
                                             "Policy forbids this flow; it cannot be approved."))
                continue
            req = ApprovalRequirement(tok, "flow", nid, [reason], satisfied=tok in approvals)
            rep.approvals.append(req)
            if req.satisfied:
                rep.diagnostics.append(info("SF411", "information flow approved: " + reason, nid))
            else:
                rep.diagnostics.append(error("SF412", "unsafe information flow blocked: " + reason, nid,
                                             f"Review the data, then re-run with --approve {tok}"))
    rep.labels = {k: max(v.values(), key=lambda s: s.rank).value if v else "public" for k, v in labels.items()}


def topo_order(wf: Workflow) -> list[str] | None:
    """Kahn's algorithm; ``None`` if the graph has a cycle."""
    ids = [n.id for n in wf.nodes]
    indeg = {i: 0 for i in ids}
    succ: dict[str, set[str]] = {i: set() for i in ids}
    for i in ids:
        for p in wf.predecessors(i):
            if p in succ and i not in succ[p]:
                succ[p].add(i)
                indeg[i] += 1
    ready = sorted(i for i in ids if indeg[i] == 0)
    order: list[str] = []
    while ready:
        cur = ready.pop(0)
        order.append(cur)
        for s in sorted(succ[cur]):
            indeg[s] -= 1
            if indeg[s] == 0:
                ready.append(s)
        ready.sort()
    return order if len(order) == len(ids) else None


def find_cycle(wf: Workflow) -> list[str]:
    """Return one cycle as a node list (empty if acyclic)."""
    color: dict[str, int] = {n.id: 0 for n in wf.nodes}
    stack: list[str] = []
    succ: dict[str, list[str]] = {n.id: [] for n in wf.nodes}
    for n in wf.nodes:
        for p in wf.predecessors(n.id):
            if p in succ:
                succ[p].append(n.id)

    def dfs(u: str) -> list[str]:
        color[u] = 1
        stack.append(u)
        for v in sorted(succ[u]):
            if color[v] == 1:
                return [*stack[stack.index(v):], v]
            if color[v] == 0:
                found = dfs(v)
                if found:
                    return found
        stack.pop()
        color[u] = 2
        return []

    for nid in sorted(color):
        if color[nid] == 0:
            cyc = dfs(nid)
            if cyc:
                return cyc
    return []
