"""Optional Claude Code ``PreToolUse`` hook: ``skillfusion guard``.

What it enforces (documented hook behaviour only):

* While a SkillFusion run is waiting on Claude-delegated steps, an *active plan*
  (``.skillfusion/active-plan.json``) lists the permission kinds those steps declared.
  Tool calls needing other kinds get ``permissionDecision: "deny"``.
* Any shell command that passes a SkillFusion ``--approve`` token gets
  ``permissionDecision: "ask"``, so a human must confirm it in Claude Code's own prompt;
  Claude cannot silently approve on the user's behalf.

What it cannot do: it never returns ``allow`` (a hook cannot widen permissions here), and it
cannot see work done outside Claude Code tool calls. Malformed input fails *open* to Claude
Code's normal permission flow (exit 0, no decision) rather than blocking unrelated work.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, TextIO

from skillfusion.security.model import TOOL_PERMISSIONS, split_permission

ACTIVE_PLAN = Path(".skillfusion") / "active-plan.json"
# Any option starting with "--ap" (argparse prefixes are disabled, but be strict anyway) or any
# approval-token-looking argument triggers a user prompt.
_APPROVE_RE = re.compile(r"--ap[a-z]*\b|\b(approve|flow):[A-Za-z0-9_\-]")
_SHELL_META = re.compile(r"[;&|`$()<>\n\r]")


def _decision(kind: str, reason: str) -> dict[str, Any]:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": kind,
                                   "permissionDecisionReason": reason}}


def evaluate(event: dict[str, Any], project_dir: Path) -> dict[str, Any] | None:
    if event.get("hook_event_name") not in (None, "PreToolUse"):
        return None
    tool = str(event.get("tool_name", ""))
    tool_input = event.get("tool_input") or {}
    if tool in ("Bash", "PowerShell"):
        cmd = str(tool_input.get("command", ""))
        if _APPROVE_RE.search(cmd):
            return _decision("ask", "SkillFusion approval tokens must be confirmed by the user, not by Claude.")
    plan_path = project_dir / ACTIVE_PLAN
    if not plan_path.is_file():
        return None
    try:
        plan = json.loads(plan_path.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    if float(plan.get("expires_at", 0)) < time.time():
        return None
    allowed = {split_permission(p)[0] for p in plan.get("allowed_permissions", [])}
    needed = set(TOOL_PERMISSIONS.get(tool, []))
    if tool.startswith("mcp__"):
        needed = {"external_api"}
    cmd = str(tool_input.get("command", ""))
    if tool in ("Bash", "PowerShell") and re.match(r"^\s*skillfusion\s", cmd) and not _SHELL_META.search(cmd):
        return None  # a single, plain CLI invocation is how Claude resumes the run
    missing = sorted(needed - allowed)
    if missing:
        return _decision("deny", f"SkillFusion run {plan.get('run_id')} is in progress; its delegated steps "
                                 f"did not declare {missing}. Ask the user before widening the plan.")
    return None


def main(stdin: TextIO | None = None, stdout: TextIO | None = None) -> int:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    try:
        event = json.loads(stdin.read() or "{}")
    except ValueError:
        return 0
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd())
    out = evaluate(event, project)
    if out is not None:
        stdout.write(json.dumps(out))
    return 0
