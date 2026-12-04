"""SkillFusion IR (``skillfusion.ir/v1``): a typed, serialisable workflow graph.

Node kinds:

* ``input``    - a user-supplied value or file
* ``skill``    - a skill invocation (``executor`` is ``builtin:<name>`` or ``claude``)
* ``adapter``  - a deterministic type conversion
* ``approval`` - an explicit human approval boundary; downstream nodes wait for its token

Edges connect ``node.port`` to ``node.port`` and carry the artifact type, the
compatibility level and any loss disclosure.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from skillfusion import IR_VERSION
from skillfusion.util import sha256_json


@dataclass
class ErrorPolicy:
    retries: int = 0
    timeout_s: float = 300.0
    on_failure: str = "fail"  # only "fail": dependents are skipped, independent branches continue

    def to_dict(self) -> dict[str, Any]:
        return {"retries": self.retries, "timeout_s": self.timeout_s, "on_failure": self.on_failure}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> ErrorPolicy:
        return cls(int(d.get("retries", 0)), float(d.get("timeout_s", 300.0)), str(d.get("on_failure", "fail")))


@dataclass
class Node:
    id: str
    kind: str
    label: str = ""
    skill: str | None = None
    skill_sha256: str | None = None
    adapter: str | None = None
    executor: str | None = None
    inputs: dict[str, str] = field(default_factory=dict)   # port -> artifact type
    outputs: dict[str, str] = field(default_factory=dict)  # port -> artifact type
    required_inputs: list[str] = field(default_factory=list)
    params: dict[str, Any] = field(default_factory=dict)
    permissions: list[str] = field(default_factory=list)
    output_sensitivity: str | None = None
    requires_approval: list[str] = field(default_factory=list)  # approval tokens
    condition: str | None = None
    error_policy: ErrorPolicy = field(default_factory=ErrorPolicy)
    checkpoint: bool = True
    retry_safe: bool = False
    trust: str | None = None
    contract: str | None = None  # explicit | reviewed | extracted | inferred
    value: Any = None            # for input nodes: literal value or path
    sensitivity: str | None = None  # for input nodes

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"id": self.id, "kind": self.kind, "label": self.label}
        for key in ("skill", "skill_sha256", "adapter", "executor", "condition", "output_sensitivity",
                    "trust", "contract", "sensitivity"):
            v = getattr(self, key)
            if v is not None:
                d[key] = v
        d["inputs"] = dict(self.inputs)
        d["outputs"] = dict(self.outputs)
        if self.required_inputs:
            d["required_inputs"] = list(self.required_inputs)
        if self.params:
            d["params"] = self.params
        d["permissions"] = list(self.permissions)
        if self.requires_approval:
            d["requires_approval"] = list(self.requires_approval)
        d["error_policy"] = self.error_policy.to_dict()
        d["checkpoint"] = self.checkpoint
        d["retry_safe"] = self.retry_safe
        if self.kind == "input":
            d["value"] = self.value
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Node:
        return cls(
            id=str(d["id"]), kind=str(d["kind"]), label=str(d.get("label", "")), skill=d.get("skill"),
            skill_sha256=d.get("skill_sha256"), adapter=d.get("adapter"), executor=d.get("executor"),
            inputs=dict(d.get("inputs", {})), outputs=dict(d.get("outputs", {})),
            required_inputs=list(d.get("required_inputs", [])), params=dict(d.get("params", {})),
            permissions=list(d.get("permissions", [])), output_sensitivity=d.get("output_sensitivity"),
            requires_approval=list(d.get("requires_approval", [])), condition=d.get("condition"),
            error_policy=ErrorPolicy.from_dict(d.get("error_policy", {})),
            checkpoint=bool(d.get("checkpoint", True)), retry_safe=bool(d.get("retry_safe", False)),
            trust=d.get("trust"), contract=d.get("contract"), value=d.get("value"),
            sensitivity=d.get("sensitivity"),
        )


@dataclass
class Edge:
    source: str  # "node.port"
    target: str  # "node.port"
    type: str
    compatibility: str = "exact"  # exact | subtype | adapter
    lossy: bool = False
    note: str = ""

    @property
    def source_node(self) -> str:
        return self.source.split(".", 1)[0]

    @property
    def target_node(self) -> str:
        return self.target.split(".", 1)[0]

    @property
    def source_port(self) -> str:
        return self.source.split(".", 1)[1]

    @property
    def target_port(self) -> str:
        return self.target.split(".", 1)[1]

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"from": self.source, "to": self.target, "type": self.type,
                             "compatibility": self.compatibility}
        if self.lossy:
            d["lossy"] = True
        if self.note:
            d["note"] = self.note
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Edge:
        return cls(str(d["from"]), str(d["to"]), str(d["type"]), str(d.get("compatibility", "exact")),
                   bool(d.get("lossy", False)), str(d.get("note", "")))


@dataclass
class Workflow:
    name: str
    task: str
    nodes: list[Node] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)
    outputs: dict[str, str] = field(default_factory=dict)  # output name -> "node.port"
    acceptance: list[str] = field(default_factory=list)
    approvals_required: list[dict[str, Any]] = field(default_factory=list)
    provenance: dict[str, Any] = field(default_factory=dict)
    composition: str = "multi-skill"  # single-skill | multi-skill
    ir_version: str = IR_VERSION

    def node(self, node_id: str) -> Node:
        for n in self.nodes:
            if n.id == node_id:
                return n
        raise KeyError(node_id)

    def has_node(self, node_id: str) -> bool:
        return any(n.id == node_id for n in self.nodes)

    def incoming(self, node_id: str) -> list[Edge]:
        return [e for e in self.edges if e.target_node == node_id]

    def outgoing(self, node_id: str) -> list[Edge]:
        return [e for e in self.edges if e.source_node == node_id]

    def predecessors(self, node_id: str) -> set[str]:
        preds = {e.source_node for e in self.incoming(node_id)}
        n = self.node(node_id)
        for tok in n.requires_approval:
            for a in self.nodes:
                if a.kind == "approval" and a.params.get("token") == tok:
                    preds.add(a.id)
        return preds

    def fingerprint(self) -> str:
        d = self.to_dict()
        d.pop("provenance", None)
        return sha256_json(d)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ir_version": self.ir_version,
            "name": self.name,
            "task": self.task,
            "composition": self.composition,
            "nodes": [n.to_dict() for n in self.nodes],
            "edges": [e.to_dict() for e in self.edges],
            "outputs": dict(self.outputs),
            "acceptance": list(self.acceptance),
            "approvals_required": list(self.approvals_required),
            "provenance": dict(self.provenance),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Workflow:
        return cls(
            name=str(d["name"]), task=str(d.get("task", "")),
            nodes=[Node.from_dict(n) for n in d.get("nodes", [])],
            edges=[Edge.from_dict(e) for e in d.get("edges", [])],
            outputs=dict(d.get("outputs", {})), acceptance=list(d.get("acceptance", [])),
            approvals_required=list(d.get("approvals_required", [])),
            provenance=dict(d.get("provenance", {})), composition=str(d.get("composition", "multi-skill")),
            ir_version=str(d.get("ir_version", IR_VERSION)),
        )
