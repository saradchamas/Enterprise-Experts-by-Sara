"""SKILL.md frontmatter parsing and Agent Skills specification validation.

Rules implemented from https://agentskills.io/specification:

* frontmatter is YAML between ``---`` fences and must start on the first line
* ``name``: required, 1-64 chars, ``[a-z0-9-]``, no leading/trailing hyphen, no ``--``,
  must match the parent directory name
* ``description``: required, 1-1024 chars
* ``compatibility``: optional, 1-500 chars
* ``metadata``: optional map of string -> string
* ``license``: optional string; ``allowed-tools``: optional space-separated string

Claude Code accepts additional fields (``argument-hint``, ``context`` ...). Those are
accepted with an informational note in portable mode, because outside Claude Code
(claude.ai uploads, Skills API) only the six spec fields are allowed.
"""

from __future__ import annotations

import re
from typing import Any

import yaml

from skillfusion.diagnostics import Diagnostic, error, info, warning

NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SPEC_FIELDS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
CLAUDE_CODE_FIELDS = {
    "when_to_use", "argument-hint", "arguments", "disable-model-invocation", "user-invocable",
    "disallowed-tools", "model", "effort", "context", "agent", "background", "hooks", "paths",
    "shell", "version",
}
MAX_FRONTMATTER_BYTES = 64 * 1024


def split_frontmatter(text: str, location: str = "SKILL.md") -> tuple[dict[str, Any] | None, int,
                                                                         list[Diagnostic]]:
    """Return ``(frontmatter, body_offset, diagnostics)``.

    YAML is parsed with ``safe_load`` only. Documents containing anchors/aliases are
    rejected to rule out alias-expansion ("billion laughs") attacks from untrusted skills.
    """
    diags: list[Diagnostic] = []
    if text.startswith("﻿"):
        text = text[1:]
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        diags.append(error("SF101", "SKILL.md does not start with a '---' frontmatter fence", location,
                           "The first line must be exactly '---'."))
        return None, 0, diags
    end = None
    offset = len(lines[0])
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
        offset += len(lines[i])
    if end is None:
        diags.append(error("SF102", "frontmatter is not closed with '---'", location))
        return None, 0, diags
    raw = "".join(lines[1:end])
    body_offset = offset + len(lines[end])
    if len(raw.encode("utf-8")) > MAX_FRONTMATTER_BYTES:
        diags.append(error("SF103", f"frontmatter exceeds {MAX_FRONTMATTER_BYTES} bytes", location))
        return None, body_offset, diags
    try:
        for event in yaml.parse(raw, Loader=yaml.SafeLoader):
            if isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None):
                diags.append(error("SF104", "YAML anchors/aliases are not allowed in frontmatter", location,
                                   "Anchors can be abused for alias-expansion attacks."))
                return None, body_offset, diags
        data = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        diags.append(error("SF105", f"invalid YAML frontmatter: {exc}".splitlines()[0], location))
        return None, body_offset, diags
    if data is None:
        data = {}
    if not isinstance(data, dict):
        diags.append(error("SF106", "frontmatter must be a YAML mapping", location))
        return None, body_offset, diags
    return {str(k): v for k, v in data.items()}, body_offset, diags


def validate_frontmatter(fm: dict[str, Any], dir_name: str | None, location: str = "SKILL.md",
                         portable: bool = False) -> list[Diagnostic]:
    """Validate against the Agent Skills spec. ``portable=True`` errors on non-spec fields."""
    diags: list[Diagnostic] = []
    name = fm.get("name")
    if name is None:
        diags.append(error("SF110", "missing required field 'name'", location))
    elif not isinstance(name, str):
        diags.append(error("SF111", "'name' must be a string", location))
    else:
        if not 1 <= len(name) <= 64:
            diags.append(error("SF112", f"'name' must be 1-64 characters (got {len(name)})", location))
        if not NAME_RE.match(name):
            diags.append(error("SF113", f"'name' {name!r} must use lowercase letters, digits and single "
                                        "hyphens, without leading/trailing hyphens", location))
        if dir_name is not None and name != dir_name:
            diags.append(error("SF114", f"'name' {name!r} does not match directory name {dir_name!r}",
                               location))
    desc = fm.get("description")
    if desc is None:
        diags.append(error("SF115", "missing required field 'description'", location))
    elif not isinstance(desc, str) or not desc.strip():
        diags.append(error("SF116", "'description' must be a non-empty string", location))
    elif len(desc) > 1024:
        diags.append(error("SF117", f"'description' exceeds 1024 characters ({len(desc)})", location))
    comp = fm.get("compatibility")
    if comp is not None and (not isinstance(comp, str) or not 1 <= len(comp) <= 500):
        diags.append(error("SF118", "'compatibility' must be a 1-500 character string", location))
    meta = fm.get("metadata")
    if meta is not None:
        if not isinstance(meta, dict):
            diags.append(error("SF119", "'metadata' must be a mapping", location))
        else:
            bad = [k for k, v in meta.items() if not isinstance(k, str) or not isinstance(v, str)]
            if bad:
                diags.append(warning("SF120", f"'metadata' values should be strings (keys: {bad})", location,
                                     "Quote numbers, e.g. version: \"1.0\"."))
    lic = fm.get("license")
    if lic is not None and not isinstance(lic, str):
        diags.append(error("SF121", "'license' must be a string", location))
    tools = fm.get("allowed-tools")
    if tools is not None and not isinstance(tools, (str, list)):
        diags.append(error("SF122", "'allowed-tools' must be a space-separated string", location))
    elif isinstance(tools, list) and portable:
        diags.append(error("SF122", "'allowed-tools' must be a space-separated string in portable mode",
                           location))
    extra = sorted(set(fm) - SPEC_FIELDS)
    cc = [k for k in extra if k in CLAUDE_CODE_FIELDS]
    unknown = [k for k in extra if k not in CLAUDE_CODE_FIELDS]
    if cc:
        if portable:
            diags.append(error("SF123", f"non-portable Claude Code fields: {cc}", location,
                               "claude.ai uploads and the Skills API reject non-spec fields."))
        else:
            diags.append(info("SF124", f"Claude Code-specific fields present: {cc}", location))
    if unknown:
        sev = error if portable else warning
        diags.append(sev("SF125", f"unknown frontmatter fields: {unknown}", location))
    return diags


def parse_allowed_tools(value: Any) -> list[str]:
    """Split an ``allowed-tools`` value into entries, keeping ``Bash(git *)`` groups intact."""
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    text = str(value)
    out: list[str] = []
    buf = ""
    depth = 0
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if (ch.isspace() or ch == ",") and depth == 0:
            if buf.strip():
                out.append(buf.strip())
            buf = ""
        else:
            buf += ch
    if buf.strip():
        out.append(buf.strip())
    return out
