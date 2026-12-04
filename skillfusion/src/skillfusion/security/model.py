"""Permission and sensitivity vocabulary.

Permissions are strings ``<kind>`` or ``<kind>:<scope>`` (for example ``file_write:sandbox``).
Unknown kinds are treated as *unknown executable actions* and are denied by default.
"""

from __future__ import annotations

from enum import Enum


class PermissionKind(str, Enum):
    FILE_READ = "file_read"
    FILE_WRITE = "file_write"
    SHELL_EXEC = "shell_exec"
    NETWORK = "network"
    EXTERNAL_API = "external_api"
    CREDENTIALS = "credentials"
    DATA_DISCLOSURE = "data_disclosure"
    DESTRUCTIVE = "destructive"
    GIT = "git"
    DEPLOY = "deploy"
    UNTRUSTED_CODE = "untrusted_code"
    MODEL = "model"  # step needs model judgment (delegated to Claude)


KNOWN_KINDS = {k.value for k in PermissionKind}

# Kinds whose presence makes a node an information *sink* (data can leave the machine/session).
EGRESS_KINDS = {PermissionKind.NETWORK.value, PermissionKind.EXTERNAL_API.value,
                PermissionKind.DATA_DISCLOSURE.value, PermissionKind.DEPLOY.value}

# Kinds that make a step "executable" (runs code or changes state).
EXECUTABLE_KINDS = {PermissionKind.SHELL_EXEC.value, PermissionKind.FILE_WRITE.value,
                    PermissionKind.DESTRUCTIVE.value, PermissionKind.GIT.value,
                    PermissionKind.DEPLOY.value, PermissionKind.UNTRUSTED_CODE.value}


def split_permission(perm: str) -> tuple[str, str | None]:
    kind, _, scope = perm.partition(":")
    return kind.strip(), (scope.strip() or None)


class Sensitivity(str, Enum):
    PUBLIC = "public"
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"
    SECRET = "secret"  # noqa: S105 - a sensitivity label, not a credential

    @property
    def rank(self) -> int:
        return _RANK[self]

    @classmethod
    def parse(cls, value: str | None, default: Sensitivity | None = None) -> Sensitivity:
        if value is None:
            return default or cls.INTERNAL
        try:
            return cls(value.lower())
        except ValueError as exc:
            raise ValueError(f"unknown sensitivity level {value!r}") from exc

    @classmethod
    def max(cls, *levels: Sensitivity) -> Sensitivity:
        return max(levels, key=lambda s: s.rank) if levels else cls.PUBLIC


_RANK = {Sensitivity.PUBLIC: 0, Sensitivity.INTERNAL: 1, Sensitivity.CONFIDENTIAL: 2, Sensitivity.SECRET: 3}


class Trust(str, Enum):
    """How much SkillFusion trusts a skill's *metadata and declared behaviour*."""

    TRUSTED = "trusted"        # explicitly pinned/trusted by the user's config, or shipped by SkillFusion
    UNVERIFIED = "unverified"  # discovered, no red flags, but not reviewed
    UNTRUSTED = "untrusted"    # discovered with security red flags (injection markers, invalid metadata...)


# Tool name (as used in Claude Code allowed-tools) -> permission kinds it implies.
TOOL_PERMISSIONS: dict[str, list[str]] = {
    "Read": ["file_read"],
    "Glob": ["file_read"],
    "Grep": ["file_read"],
    "LS": ["file_read"],
    "Write": ["file_write"],
    "Edit": ["file_write"],
    "MultiEdit": ["file_write"],
    "NotebookEdit": ["file_write"],
    "Bash": ["shell_exec"],
    "PowerShell": ["shell_exec"],
    "WebFetch": ["network"],
    "WebSearch": ["network"],
    "Agent": ["model"],
    "Task": ["model"],
}
