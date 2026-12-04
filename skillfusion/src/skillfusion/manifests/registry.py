"""The skill registry: discovered records joined with their capability manifests."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from skillfusion.config import Config
from skillfusion.contracts.types import DEFAULT_TYPES, TypeRegistry
from skillfusion.diagnostics import Diagnostic
from skillfusion.discovery.scanner import DiscoveryResult, SkillRecord, discover
from skillfusion.manifests.extractor import build_manifest
from skillfusion.manifests.model import CapabilityManifest
from skillfusion.security.model import Trust
from skillfusion.util import sha256_json


@dataclass
class Skill:
    record: SkillRecord
    manifest: CapabilityManifest
    diagnostics: list[Diagnostic] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.record.name

    @property
    def qualified_name(self) -> str:
        return self.record.qualified_name

    @property
    def trust(self) -> Trust:
        return self.record.trust

    @property
    def verified(self) -> bool:
        return self.manifest.provenance.verified and self.trust is Trust.TRUSTED

    def summary(self) -> dict[str, Any]:
        m = self.manifest
        return {
            "name": self.qualified_name,
            "description": self.record.description,
            "source": self.record.source.value,
            "trust": self.trust.value,
            "contract": m.provenance.method,
            "confidence": m.provenance.confidence,
            "verified": self.verified,
            "executor": m.executor,
            "inputs": [f"{p.name}:{p.type}" for p in m.inputs],
            "outputs": [f"{p.name}:{p.type}" for p in m.outputs],
            "permissions": m.permissions,
        }


class SkillRegistry:
    def __init__(self, skills: list[Skill], types: TypeRegistry | None = None,
                 discovery: DiscoveryResult | None = None) -> None:
        self.types = types or DEFAULT_TYPES
        self.discovery = discovery
        self._skills: dict[str, Skill] = {}
        for s in skills:
            self._skills[s.qualified_name] = s

    @classmethod
    def from_config(cls, cfg: Config, types: TypeRegistry | None = None, use_cache: bool = True) -> SkillRegistry:
        types = types or DEFAULT_TYPES
        result = discover(cfg, use_cache=use_cache)
        skills: list[Skill] = []
        for rec in result.active():
            ext = build_manifest(rec, types)
            skills.append(Skill(rec, ext.manifest, rec.diagnostics + ext.diagnostics))
        return cls(skills, types, result)

    def all(self) -> list[Skill]:
        return list(self._skills.values())

    def get(self, name: str) -> Skill | None:
        if name in self._skills:
            return self._skills[name]
        for s in self._skills.values():
            if s.name == name:
                return s
        return None

    def producers_of(self, type_name: str) -> list[tuple[Skill, str]]:
        """Skills with an output port whose type is ``type_name`` or a subtype of it."""
        out: list[tuple[Skill, str]] = []
        for s in self._skills.values():
            for p in s.manifest.outputs:
                if self.types.is_subtype(p.type, type_name):
                    out.append((s, p.name))
        return out

    def fingerprint(self) -> str:
        return sha256_json(sorted((s.qualified_name, s.record.content_sha256, s.manifest.to_dict()["outputs"],
                                   s.manifest.to_dict()["inputs"], s.trust.value) for s in self._skills.values()))
