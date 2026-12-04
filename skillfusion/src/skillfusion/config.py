"""Configuration loading (``.skillfusion/config.json``).

Example::

    {
      "skill_dirs": ["examples/skills"],
      "trusted_dirs": ["examples/skills"],
      "trusted_skills": {"pdf-generator": "*"},
      "exclude": ["**/deprecated-*"],
      "include_default_locations": true,
      "available_tools": ["Read", "Write", "Bash"],
      "policy": {"permissions": {"network": "deny"}},
      "history": {"enabled": false}
    }

All relative paths are resolved against the directory that contains ``.skillfusion/``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from skillfusion.security.policy import Policy
from skillfusion.util import read_json

CONFIG_DIRNAME = ".skillfusion"
CONFIG_FILENAME = "config.json"


@dataclass
class Config:
    project_dir: Path
    skill_dirs: list[Path] = field(default_factory=list)
    trusted_dirs: list[Path] = field(default_factory=list)
    trusted_skills: dict[str, str] = field(default_factory=dict)  # name -> sha256 or "*"
    exclude: list[str] = field(default_factory=list)
    include_default_locations: bool = True
    available_tools: list[str] | None = None  # None = unknown (warn instead of error)
    policy: Policy = field(default_factory=Policy)
    history_enabled: bool = False
    home_dir: Path | None = None
    cache_dir: Path | None = None
    max_skill_md_bytes: int = 256 * 1024
    max_depth: int = 6

    @property
    def state_dir(self) -> Path:
        return self.cache_dir or (self.project_dir / CONFIG_DIRNAME)

    @property
    def home(self) -> Path:
        return self.home_dir or Path.home()


def _resolve_paths(base: Path, values: list[Any]) -> list[Path]:
    out: list[Path] = []
    for v in values:
        p = Path(os.path.expandvars(os.path.expanduser(str(v))))
        out.append(p if p.is_absolute() else (base / p))
    return out


def load_config(project_dir: Path | None = None, config_path: Path | None = None,
                home_dir: Path | None = None) -> Config:
    project = (project_dir or Path.cwd()).resolve()
    path = config_path or (project / CONFIG_DIRNAME / CONFIG_FILENAME)
    cfg = Config(project_dir=project, home_dir=home_dir)
    if not path.is_file():
        return cfg
    data = read_json(path)
    if not isinstance(data, dict):
        raise ValueError(f"{path}: config must be a JSON object")
    base = path.parent.parent if path.parent.name == CONFIG_DIRNAME else path.parent
    cfg.skill_dirs = _resolve_paths(base, data.get("skill_dirs", []))
    cfg.trusted_dirs = _resolve_paths(base, data.get("trusted_dirs", []))
    cfg.trusted_skills = {str(k): str(v) for k, v in (data.get("trusted_skills") or {}).items()}
    cfg.exclude = [str(x) for x in data.get("exclude", [])]
    cfg.include_default_locations = bool(data.get("include_default_locations", True))
    tools = data.get("available_tools")
    cfg.available_tools = [str(t) for t in tools] if isinstance(tools, list) else None
    if isinstance(data.get("policy"), dict):
        cfg.policy = Policy.from_dict(data["policy"])
    elif isinstance(data.get("policy"), str):
        cfg.policy = Policy.load(_resolve_paths(base, [data["policy"]])[0])
    cfg.history_enabled = bool((data.get("history") or {}).get("enabled", False))
    if data.get("cache_dir"):
        cfg.cache_dir = _resolve_paths(base, [data["cache_dir"]])[0]
    return cfg
