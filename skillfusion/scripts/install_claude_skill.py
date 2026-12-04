"""Install the SkillFusion Claude Code skill (explicit, user-run; never overwrites silently).

    python scripts/install_claude_skill.py --scope project   # ./.claude/skills/skillfusion
    python scripts/install_claude_skill.py --scope user      # ~/.claude/skills/skillfusion
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "claude" / "skills" / "skillfusion"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scope", choices=["project", "user"], required=True)
    ap.add_argument("--project", default=".", help="project root for --scope project")
    ap.add_argument("--force", action="store_true", help="replace an existing installation")
    args = ap.parse_args()
    base = (Path(args.project).resolve() if args.scope == "project" else Path.home()) / ".claude" / "skills"
    dest = base / "skillfusion"
    if dest.exists() and not args.force:
        print(f"{dest} already exists; re-run with --force to replace it", file=sys.stderr)
        return 1
    if dest.exists():
        shutil.rmtree(dest)
    base.mkdir(parents=True, exist_ok=True)
    shutil.copytree(SRC, dest)
    print(f"installed SkillFusion skill to {dest}")
    if shutil.which("skillfusion") is None:
        print("note: the 'skillfusion' CLI is not on PATH yet; run: pip install skillfusion (or pip install -e .)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
