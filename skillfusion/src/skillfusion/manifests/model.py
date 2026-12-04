"""Skill Capability Manifest (``skillfusion.capability/v1``).

Standard SKILL.md files do *not* contain machine-readable input/output contracts.
A capability manifest records them, together with *how they were obtained*:

* ``explicit``  - author-supplied ``skillfusion.manifest.json`` next to SKILL.md
* ``reviewed``  - a human reviewed and approved the contract (only honoured for trusted skills)
* ``extracted`` - deterministic extraction from frontmatter (tools, permissions)
* ``inferred``  - heuristic/AI inference from prose; never treated as verified
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from skillfusion import MANIFEST_VERSION

PROVENANCE_METHODS = ("explicit", "reviewed", "extracted", "inferred")


@dataclass
class Port:
    name: str
    type: str
    required: bool = True
    description: str = ""
    sensitivity: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        return {k: v for k, v in d.items() if v not in (None, "")}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Port:
        return cls(name=str(d["name"]), type=str(d["type"]), required=bool(d.get("required", True)),
                   description=str(d.get("description", "")), sensitivity=d.get("sensitivity"))


@dataclass
class Provenance:
    method: str = "inferred"
    confidence: float = 0.0
    verified: bool = False
    evidence: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CapabilityManifest:
    skill: str
    description: str = ""
    version: str = "0.0.0"
    contract_version: str = "1.0.0"
    tasks: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    inputs: list[Port] = field(default_factory=list)
    outputs: list[Port] = field(default_factory=list)
    permissions: list[str] = field(default_factory=list)
    side_effects: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    environment: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    error_conditions: list[str] = field(default_factory=list)
    retry_safe: bool = False
    output_sensitivity: str | None = None
    executor: str = "claude"  # "claude" (delegated) or "builtin:<name>" (registered deterministic executor)
    params: dict[str, Any] = field(default_factory=dict)
    acceptance: list[str] = field(default_factory=list)
    cost: float = 1.0
    # Dependencies and environment: {"skills": [...], "optional_skills": [...], "commands": [...],
    # "files": [...], "os": ["linux", "darwin", "windows"], "python": ">=3.11"}
    requires: dict[str, Any] = field(default_factory=dict)
    resources: dict[str, Any] = field(default_factory=dict)  # {"disk_mb": 50, "memory_mb": 256, "network": false}
    conflicts_with: list[str] = field(default_factory=list)  # permission kinds that must not appear downstream
    provenance: Provenance = field(default_factory=Provenance)
    manifest_version: str = MANIFEST_VERSION

    def input(self, name: str) -> Port | None:
        return next((p for p in self.inputs if p.name == name), None)

    def output(self, name: str) -> Port | None:
        return next((p for p in self.outputs if p.name == name), None)

    @property
    def deterministic(self) -> bool:
        return self.executor.startswith("builtin:")

    def to_dict(self) -> dict[str, Any]:
        return {
            "manifest_version": self.manifest_version,
            "skill": self.skill,
            "description": self.description,
            "version": self.version,
            "contract_version": self.contract_version,
            "tasks": self.tasks,
            "keywords": self.keywords,
            "inputs": [p.to_dict() for p in self.inputs],
            "outputs": [p.to_dict() for p in self.outputs],
            "permissions": self.permissions,
            "side_effects": self.side_effects,
            "tools": self.tools,
            "environment": self.environment,
            "limitations": self.limitations,
            "error_conditions": self.error_conditions,
            "retry_safe": self.retry_safe,
            "output_sensitivity": self.output_sensitivity,
            "executor": self.executor,
            "params": self.params,
            "acceptance": self.acceptance,
            "cost": self.cost,
            "requires": self.requires,
            "resources": self.resources,
            "conflicts_with": self.conflicts_with,
            "provenance": self.provenance.to_dict(),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> CapabilityManifest:
        prov = d.get("provenance") or {}
        return cls(
            skill=str(d["skill"]),
            description=str(d.get("description", "")),
            version=str(d.get("version", "0.0.0")),
            contract_version=str(d.get("contract_version", "1.0.0")),
            tasks=[str(x) for x in d.get("tasks", [])],
            keywords=[str(x) for x in d.get("keywords", [])],
            inputs=[Port.from_dict(p) for p in d.get("inputs", [])],
            outputs=[Port.from_dict(p) for p in d.get("outputs", [])],
            permissions=[str(x) for x in d.get("permissions", [])],
            side_effects=[str(x) for x in d.get("side_effects", [])],
            tools=[str(x) for x in d.get("tools", [])],
            environment=[str(x) for x in d.get("environment", [])],
            limitations=[str(x) for x in d.get("limitations", [])],
            error_conditions=[str(x) for x in d.get("error_conditions", [])],
            retry_safe=bool(d.get("retry_safe", False)),
            output_sensitivity=d.get("output_sensitivity"),
            executor=str(d.get("executor", "claude")),
            params=dict(d.get("params") or {}),
            acceptance=[str(x) for x in d.get("acceptance", [])],
            cost=float(d.get("cost", 1.0)),
            requires=dict(d.get("requires") or {}),
            resources=dict(d.get("resources") or {}),
            conflicts_with=[str(x) for x in d.get("conflicts_with", [])],
            provenance=Provenance(
                method=str(prov.get("method", "explicit")),
                confidence=float(prov.get("confidence", 1.0)),
                verified=bool(prov.get("verified", False)),
                evidence=[str(x) for x in prov.get("evidence", [])],
            ),
            manifest_version=str(d.get("manifest_version", MANIFEST_VERSION)),
        )
