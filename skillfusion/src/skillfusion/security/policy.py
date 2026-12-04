"""Execution policy: what a workflow may do without, with, or never with approval.

The policy is evaluated across the whole workflow by :mod:`skillfusion.security.analyzer`.
Policies are data (JSON) and are never modified by execution history.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from skillfusion.util import read_json


class Decision(str, Enum):
    ALLOW = "allow"
    APPROVE = "approve"  # allowed only with an explicit approval token
    DENY = "deny"


DEFAULT_PERMISSION_RULES: dict[str, Decision] = {
    "file_read": Decision.ALLOW,
    "file_read:sandbox": Decision.ALLOW,
    "file_write:sandbox": Decision.ALLOW,      # writes confined to the run's sandbox directory
    "file_write": Decision.APPROVE,             # writes anywhere else (workspace, user files)
    "file_write:workspace": Decision.APPROVE,
    "shell_exec": Decision.APPROVE,
    "shell_exec:sandbox": Decision.APPROVE,
    "network": Decision.APPROVE,
    "external_api": Decision.APPROVE,
    "credentials": Decision.APPROVE,
    "data_disclosure": Decision.APPROVE,
    "destructive": Decision.APPROVE,
    "git": Decision.APPROVE,
    "git:read": Decision.ALLOW,
    "deploy": Decision.APPROVE,
    "untrusted_code": Decision.DENY,
    "model": Decision.ALLOW,
}


@dataclass
class Policy:
    permissions: dict[str, Decision] = field(default_factory=lambda: dict(DEFAULT_PERMISSION_RULES))
    # Sensitivity level -> decision when data of that level reaches an egress sink.
    egress: dict[str, Decision] = field(default_factory=lambda: {
        "public": Decision.ALLOW,
        "internal": Decision.APPROVE,
        "confidential": Decision.APPROVE,
        "secret": Decision.DENY,
    })
    unknown_permission: Decision = Decision.DENY
    untrusted_skill_executable: Decision = Decision.DENY
    require_verified_contracts: bool = False
    allowed_hosts: list[str] = field(default_factory=list)
    # Trusted builtin executors confined to the sandbox may run shell without approval.
    # Running project code (e.g. its test suite) executes that code as the user. This is not OS-level
    # isolation, so it needs explicit approval by default.
    trusted_sandbox_shell: Decision = Decision.APPROVE

    def decide(self, perm: str) -> Decision:
        if perm in self.permissions:
            return self.permissions[perm]
        kind = perm.split(":", 1)[0]
        if kind in self.permissions:
            return self.permissions[kind]
        return self.unknown_permission

    def to_dict(self) -> dict[str, Any]:
        return {
            "permissions": {k: v.value for k, v in sorted(self.permissions.items())},
            "egress": {k: v.value for k, v in self.egress.items()},
            "unknown_permission": self.unknown_permission.value,
            "untrusted_skill_executable": self.untrusted_skill_executable.value,
            "require_verified_contracts": self.require_verified_contracts,
            "allowed_hosts": list(self.allowed_hosts),
            "trusted_sandbox_shell": self.trusted_sandbox_shell.value,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Policy:
        pol = cls()
        for k, v in (data.get("permissions") or {}).items():
            pol.permissions[str(k)] = Decision(v)
        for k, v in (data.get("egress") or {}).items():
            pol.egress[str(k)] = Decision(v)
        if "unknown_permission" in data:
            pol.unknown_permission = Decision(data["unknown_permission"])
        if "untrusted_skill_executable" in data:
            pol.untrusted_skill_executable = Decision(data["untrusted_skill_executable"])
        pol.require_verified_contracts = bool(data.get("require_verified_contracts", False))
        pol.allowed_hosts = [str(h).lower() for h in data.get("allowed_hosts", [])]
        if "trusted_sandbox_shell" in data:
            pol.trusted_sandbox_shell = Decision(data["trusted_sandbox_shell"])
        return pol

    @classmethod
    def load(cls, path: Path) -> Policy:
        return cls.from_dict(read_json(path))
