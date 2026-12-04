"""Export a compiled (and ideally verified) workflow as a reusable Agent Skills package.

The package *references* its dependencies by qualified name and SKILL.md hash; it never
copies third-party skill code or assets. Nothing is written into a Claude skills directory
unless the caller explicitly opts in with ``install=True``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from skillfusion import MANIFEST_VERSION, __version__
from skillfusion.compiler.ir import Workflow
from skillfusion.contracts.validate import validate_named
from skillfusion.diagnostics import Diagnostic, error, has_errors, warning
from skillfusion.discovery.frontmatter import NAME_RE, split_frontmatter, validate_frontmatter
from skillfusion.manifests.registry import SkillRegistry
from skillfusion.util import write_json


@dataclass
class ExportResult:
    path: Path | None
    diagnostics: list[Diagnostic] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    verified: bool = False


def _is_skills_install_dir(path: Path, home: Path) -> bool:
    p = path.resolve()
    targets = [home / ".claude" / "skills"]
    if any(str(p).startswith(str(t.resolve())) for t in targets):
        return True
    return any(part == ".claude" for part in p.parts) and "skills" in p.parts


def export_composite(wf: Workflow, registry: SkillRegistry, out_dir: Path, name: str | None = None,
                     description: str | None = None, run_summary: dict[str, Any] | None = None,
                     allow_unverified: bool = False, install: bool = False, force: bool = False,
                     home: Path | None = None) -> ExportResult:
    diags: list[Diagnostic] = []
    skill_name = name or wf.name
    if not NAME_RE.match(skill_name) or len(skill_name) > 64:
        diags.append(error("SF701", f"invalid skill name {skill_name!r}"))
        return ExportResult(None, diags)
    from skillfusion.runtime.orchestrator import verify_summary

    authentic = bool(run_summary) and verify_summary(run_summary or {}) \
        and (run_summary or {}).get("workflow_fingerprint") == wf.fingerprint()
    if run_summary and not authentic:
        diags.append(error("SF709", "run summary is not an authentic record of this workflow (signature or "
                                    "fingerprint mismatch)", hint="Re-run the workflow on this machine."))
        return ExportResult(None, diags)
    verified = bool(authentic and (run_summary or {}).get("status") == "completed"
                    and ((run_summary or {}).get("validation") or {}).get("passed"))
    if not verified and not allow_unverified:
        diags.append(error("SF702", "workflow has no successful, validated run; refusing to export",
                           hint="Execute it first and pass --run <run_dir>, or use --allow-unverified "
                                "(exported as experimental)."))
        return ExportResult(None, diags)
    if _is_skills_install_dir(out_dir, home or Path.home()) and not install:
        diags.append(error("SF704", f"{out_dir} is a Claude skills directory; pass --install to write there"))
        return ExportResult(None, diags)
    target = out_dir / skill_name
    if target.exists() and not force:
        diags.append(error("SF705", f"{target} already exists; refusing to overwrite (use --force)"))
        return ExportResult(None, diags)
    deps: list[dict[str, Any]] = []
    for n in wf.nodes:
        if n.kind != "skill":
            continue
        s = registry.get(n.skill or "")
        current = s.record.content_sha256 if s else None
        if s is None:
            diags.append(warning("SF706", f"dependency {n.skill} is not currently installed"))
        elif current != n.skill_sha256:
            diags.append(warning("SF707", f"dependency {n.skill} changed since compilation"))
        deps.append({"skill": str(n.skill), "sha256": n.skill_sha256, "executor": n.executor,
                     "source": s.record.source.value if s else "missing"})
    perms = sorted({p for n in wf.nodes for p in n.permissions})
    inputs = [n for n in wf.nodes if n.kind == "input"]
    delegated = [n.id for n in wf.nodes if n.executor == "claude"]
    desc = description or (f"Composite workflow: {wf.task.strip()[:300]} Built by SkillFusion from "
                           f"{len(deps)} skills ({', '.join(d['skill'] for d in deps)[:400]}).")
    desc = desc[:1024]
    input_flags = " ".join(f"--input {n.id[3:]}:{n.outputs['value']}=<value|@path>" for n in inputs)
    skill_md = _render_skill_md(skill_name, desc, wf, deps, perms, input_flags, delegated, verified)
    fm, _, fdiags = split_frontmatter(skill_md)
    diags += fdiags
    if fm is not None:
        diags += [d for d in validate_frontmatter(fm, skill_name, portable=True) if d.severity.value == "error"]
    manifest = {
        "manifest_version": MANIFEST_VERSION, "skill": skill_name, "description": desc,
        "version": "0.1.0", "contract_version": "1.0.0", "tasks": ["composite"],
        "keywords": sorted({k for d in deps for k in d["skill"].split("-")})[:20],
        "inputs": [{"name": n.id[3:], "type": n.outputs["value"]} for n in inputs],
        "outputs": [{"name": k, "type": wf.node(v.split(".")[0]).outputs[v.split(".")[1]]}
                    for k, v in wf.outputs.items()],
        "permissions": perms, "executor": "claude", "acceptance": wf.acceptance,
        "provenance": {"method": "explicit", "confidence": 1.0 if verified else 0.5, "verified": False,
                       "evidence": [f"exported from workflow fingerprint {wf.fingerprint()}"]},
    }
    merrs = validate_named(manifest, "capability-manifest")
    for e in merrs:
        diags.append(error("SF708", f"generated manifest invalid: {e}"))
    if has_errors(diags):
        return ExportResult(None, diags)
    portable = Workflow.from_dict(wf.to_dict())
    for n in portable.nodes:
        if n.kind == "input":
            n.value = None  # never ship the user's literal inputs or absolute paths
    target.mkdir(parents=True, exist_ok=True)
    (target / "references").mkdir(exist_ok=True)
    (target / "SKILL.md").write_text(skill_md, "utf-8")
    write_json(target / "workflow.sfir.json", portable.to_dict())
    write_json(target / "skillfusion.manifest.json", manifest)
    (target / "references" / "DEPENDENCIES.md").write_text(_render_deps(deps, perms), "utf-8")
    files = ["SKILL.md", "workflow.sfir.json", "skillfusion.manifest.json", "references/DEPENDENCIES.md"]
    return ExportResult(target, diags, files, verified)


def _render_skill_md(name: str, desc: str, wf: Workflow, deps: list[dict[str, Any]], perms: list[str],
                     input_flags: str, delegated: list[str], verified: bool) -> str:
    esc = desc.replace("\\", "\\\\").replace('"', '\\"')
    def mode(d: dict[str, Any]) -> str:
        return "deterministic" if str(d["executor"]).startswith("builtin:") else "Claude"

    steps = "\n".join(f"{i}. `{d['skill']}` ({mode(d)})"
                      for i, d in enumerate(deps, 1))
    status = "verified by a successful validated run" if verified else "EXPERIMENTAL (not verified by a run)"
    return f"""---
name: {name}
description: "{esc}"
license: MIT
compatibility: "Requires the skillfusion CLI (pip install skillfusion) and the dependency skills listed in \
  references/DEPENDENCIES.md."
metadata:
  generator: "skillfusion {__version__}"
  workflow-fingerprint: "{wf.fingerprint()[:16]}"
  status: "{'verified' if verified else 'experimental'}"
---

# {name}

Composite workflow generated by SkillFusion; {status}.

Task it was built for: {wf.task.strip() or '(spec)'}

## Steps

{steps}

## How to run

1. Validate first (re-checks contracts, permissions and that dependencies are unchanged):
   `skillfusion validate ${{CLAUDE_SKILL_DIR}}/workflow.sfir.json`
2. Execute: `skillfusion execute ${{CLAUDE_SKILL_DIR}}/workflow.sfir.json {input_flags}`
3. If the run stops with status `delegated`, read `handoff.md` in the run directory, perform those
   steps ({', '.join(delegated) or 'none in this workflow'}) with the named skills, and resume with
   `--resume <run_dir> --provide <node>.<port>=<file>`.
4. If it stops with `awaiting_approval` or `blocked`, show the user the reasons and the required
   `--approve` tokens. Never pass an approval token the user did not explicitly give.

## Permissions this workflow needs

{chr(10).join(f'- `{p}`' for p in perms) or '- none'}

## Validation

Acceptance checks: {', '.join(wf.acceptance)}. A check that did not run is reported as `not_run`,
never as passed.

See [dependencies](references/DEPENDENCIES.md).
"""


def _render_deps(deps: list[dict[str, Any]], perms: list[str]) -> str:
    lines = ["# Dependencies", "", "This composite references (does not copy) these skills:", "",
             "| Skill | Executor | Source | SKILL.md sha256 |", "|---|---|---|---|"]
    lines += [f"| {d['skill']} | {d['executor']} | {d['source']} | `{(d['sha256'] or '')[:16]}` |" for d in deps]
    lines += ["", "If a dependency's hash changes, `skillfusion validate` warns (SF707) before running.", ""]
    return "\n".join(lines)
