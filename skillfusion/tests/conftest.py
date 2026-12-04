from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from skillfusion.config import Config
from skillfusion.manifests.registry import SkillRegistry

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"
EXAMPLE_SKILLS = EXAMPLES / "skills"
DATA = EXAMPLES / "data"


def write_skill(base: Path, name: str, description: str = "A test skill. Use for tests.",
                extra_fm: str = "", body: str = "Instructions.\n", manifest: dict[str, Any] | None = None,
                dirname: str | None = None) -> Path:
    d = base / (dirname or name)
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {json.dumps(description)}\n{extra_fm}---\n\n{body}",
                                encoding="utf-8")
    if manifest is not None:
        m = {"manifest_version": "skillfusion.capability/v1", "skill": name, **manifest}
        (d / "skillfusion.manifest.json").write_text(json.dumps(m), encoding="utf-8")
    return d


def make_config(tmp_path: Path, skill_dirs: list[Path], trusted: list[Path] | None = None, **kw: Any) -> Config:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    project = tmp_path / "project"
    project.mkdir(exist_ok=True)
    (project / ".git").mkdir(exist_ok=True)
    cfg = Config(project_dir=project, skill_dirs=skill_dirs, trusted_dirs=trusted or [], home_dir=home,
                 include_default_locations=kw.pop("include_default_locations", True), **kw)
    return cfg


@pytest.fixture()
def example_cfg(tmp_path: Path) -> Config:
    return make_config(tmp_path, [EXAMPLE_SKILLS], [EXAMPLE_SKILLS])


@pytest.fixture()
def example_registry(example_cfg: Config) -> SkillRegistry:
    return SkillRegistry.from_config(example_cfg, use_cache=False)


@pytest.fixture()
def sample_project(tmp_path: Path) -> Path:
    dst = tmp_path / "sample_project"
    shutil.copytree(DATA / "sample_project", dst)
    return dst


@pytest.fixture(autouse=True)
def _isolated_run_keys(tmp_path_factory, monkeypatch):
    """Per-run HMAC keys go to a temp dir instead of ~/.skillfusion during tests."""
    monkeypatch.setenv("SKILLFUSION_KEY_DIR", str(tmp_path_factory.mktemp("run-keys")))
