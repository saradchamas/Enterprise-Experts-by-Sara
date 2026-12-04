"""Dependency, environment and resource checks for the skills selected into a workflow.

Nothing here executes a skill: commands are only looked up on PATH (``shutil.which``), files
are only checked for existence inside the skill folder, and disk space is read with
``shutil.disk_usage``.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from skillfusion.compiler.ir import Workflow
from skillfusion.diagnostics import Diagnostic, error, info, warning
from skillfusion.manifests.registry import Skill, SkillRegistry
from skillfusion.security.model import split_permission
from skillfusion.util import UnsafePathError, safe_join


def current_os() -> str:
    if sys.platform.startswith("win"):
        return "windows"
    return "darwin" if sys.platform == "darwin" else "linux"


def check_requirements(node_id: str, skill: Skill, registry: SkillRegistry, diags: list[Diagnostic],
                       state_dir: Path | None = None) -> None:
    req = skill.manifest.requires
    for dep in req.get("skills", []):
        if registry.get(dep) is None:
            diags.append(error("SF327", f"skill '{skill.name}' requires skill '{dep}', which is not installed",
                               node_id, "Install the dependency or remove this step."))
    for dep in req.get("optional_skills", []):
        if registry.get(dep) is None:
            diags.append(info("SF327", f"optional dependency '{dep}' of '{skill.name}' is not installed", node_id))
    for cmd in req.get("commands", []):
        if shutil.which(cmd) is None:
            diags.append(error("SF328", f"skill '{skill.name}' needs the command '{cmd}', which is not on PATH",
                               node_id))
    oses = req.get("os") or []
    if oses and current_os() not in oses:
        diags.append(error("SF329", f"skill '{skill.name}' supports {oses}, not {current_os()}", node_id))
    py = req.get("python")
    if py:
        major, minor = (int(x) for x in py[2:].split("."))
        if sys.version_info[:2] < (major, minor):
            diags.append(error("SF329", f"skill '{skill.name}' needs Python {py}", node_id))
    for rel in req.get("files", []):
        try:
            ok = safe_join(skill.record.directory, rel).exists()
        except UnsafePathError:
            ok = False
        if not ok:
            diags.append(error("SF330", f"skill '{skill.name}' is missing its required file '{rel}'", node_id))
    res = skill.manifest.resources
    disk = res.get("disk_mb")
    if disk:
        base = state_dir if state_dir and state_dir.exists() else Path.cwd()
        free = shutil.disk_usage(base).free / 1e6
        if free < float(disk):
            diags.append(error("SF331", f"skill '{skill.name}' needs {disk} MB of disk; {free:.0f} MB free", node_id))
    if res.get("network") and not any(split_permission(p)[0] in ("network", "external_api")
                                      for p in skill.manifest.permissions):
        diags.append(warning("SF331", f"skill '{skill.name}' says it needs the network but declares no network "
                                      "permission", node_id))


def check_conflicts(wf: Workflow, registry: SkillRegistry, diags: list[Diagnostic]) -> None:
    """A skill may forbid certain permission kinds anywhere downstream of its outputs."""
    for n in wf.nodes:
        s = registry.get(n.skill or "") if n.kind == "skill" else None
        if s is None or not s.manifest.conflicts_with:
            continue
        seen, frontier = {n.id}, [n.id]
        while frontier:
            cur = frontier.pop()
            for e in wf.outgoing(cur):
                if e.target_node not in seen:
                    seen.add(e.target_node)
                    frontier.append(e.target_node)
        for nid in sorted(seen - {n.id}):
            hit = sorted({split_permission(p)[0] for p in wf.node(nid).permissions} & set(s.manifest.conflicts_with))
            if hit:
                diags.append(error("SF406", f"conflicting permissions: '{s.name}' forbids {hit} downstream, but "
                                            f"step '{nid}' uses them", nid,
                                   "Remove the step or use a skill without that restriction."))
