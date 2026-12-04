"""Read-only, cross-platform skill discovery.

Discovery never executes anything: it lists directories, reads at most
``max_skill_md_bytes`` of each ``SKILL.md`` and parses frontmatter with ``yaml.safe_load``.
Skill bodies are *not* loaded here (lazy loading keeps token and memory cost low).
"""

from __future__ import annotations

import fnmatch
import json
import os
import sys
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from skillfusion.config import Config
from skillfusion.diagnostics import Diagnostic, error, info, warning
from skillfusion.discovery.frontmatter import split_frontmatter, validate_frontmatter
from skillfusion.security.injection import scan_text
from skillfusion.security.model import Trust
from skillfusion.util import is_within, read_json, sha256_bytes, write_json

MANIFEST_FILENAME = "skillfusion.manifest.json"
INDEX_VERSION = 2


class SourceKind(str, Enum):
    ENTERPRISE = "enterprise"
    USER = "user"
    PROJECT = "project"
    NESTED = "nested"
    SYNCED = "synced"
    PLUGIN = "plugin"
    CONFIGURED = "configured"


# Claude Code precedence for same-named, non-namespaced skills: enterprise > personal > project.
PRECEDENCE = {SourceKind.ENTERPRISE: 0, SourceKind.USER: 1, SourceKind.PROJECT: 2, SourceKind.NESTED: 3,
              SourceKind.CONFIGURED: 4, SourceKind.SYNCED: 5, SourceKind.PLUGIN: 6}


@dataclass(frozen=True)
class Root:
    path: Path
    kind: SourceKind
    plugin: str | None = None
    plugin_version: str | None = None


@dataclass
class SkillRecord:
    name: str
    directory: Path
    skill_md: Path
    source: SourceKind
    root: Path
    frontmatter: dict[str, Any]
    body_offset: int
    content_sha256: str
    size: int
    mtime_ns: int
    trust: Trust = Trust.UNVERIFIED
    symlink_target: Path | None = None
    plugin: str | None = None
    version: str | None = None
    has_scripts: bool = False
    has_manifest: bool = False
    top_level_files: list[str] = field(default_factory=list)
    injection_flags: list[str] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)
    shadowed_by: str | None = None

    @property
    def qualified_name(self) -> str:
        if self.source is SourceKind.PLUGIN and self.plugin:
            return f"{self.plugin}:{self.name}"
        if self.source is SourceKind.SYNCED:
            return f"anthropic-skills:{self.name}"
        return self.name

    @property
    def description(self) -> str:
        d = self.frontmatter.get("description")
        return d if isinstance(d, str) else ""

    def load_body(self) -> str:
        """Lazily read the instruction body (only when a skill is actually inspected)."""
        raw = self.skill_md.read_bytes()
        text = raw.decode("utf-8", errors="replace")
        return text[self.body_offset:] if self.body_offset <= len(text) else ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "qualified_name": self.qualified_name,
            "description": self.description,
            "source": self.source.value,
            "path": str(self.directory),
            "symlink_target": str(self.symlink_target) if self.symlink_target else None,
            "plugin": self.plugin,
            "version": self.version,
            "sha256": self.content_sha256,
            "trust": self.trust.value,
            "has_scripts": self.has_scripts,
            "has_manifest": self.has_manifest,
            "injection_flags": self.injection_flags,
            "shadowed_by": self.shadowed_by,
            "diagnostics": [d.to_dict() for d in self.diagnostics],
        }


@dataclass
class DiscoveryResult:
    skills: list[SkillRecord]
    diagnostics: list[Diagnostic]
    roots: list[Root]
    elapsed_ms: float = 0.0
    cache_hits: int = 0

    def active(self) -> list[SkillRecord]:
        """Skills that are not shadowed by a higher-precedence skill of the same name."""
        return [s for s in self.skills if s.shadowed_by is None]

    def by_name(self, name: str) -> SkillRecord | None:
        for s in self.active():
            if name in (s.name, s.qualified_name):
                return s
        return None


# ------------------------------------------------------------------ root enumeration


def default_roots(cfg: Config) -> list[Root]:
    roots: list[Root] = []
    home = cfg.home
    project = cfg.project_dir
    if cfg.include_default_locations:
        for d in _enterprise_dirs():
            roots.append(Root(d / ".claude" / "skills", SourceKind.ENTERPRISE))
        roots.append(Root(home / ".claude" / "skills", SourceKind.USER))
        roots.append(Root(home / ".claude" / "skills" / "synced", SourceKind.SYNCED))
        # Project skills: start directory and every parent up to the repository root.
        for d in _project_chain(project):
            roots.append(Root(d / ".claude" / "skills", SourceKind.PROJECT))
        roots.extend(_plugin_roots(home / ".claude" / "plugins", cfg.max_depth))
    for d in cfg.skill_dirs:
        roots.append(Root(d, SourceKind.CONFIGURED))
    # De-duplicate identical root paths while keeping the first (highest precedence) kind.
    seen: set[str] = set()
    unique: list[Root] = []
    for r in roots:
        key = os.path.normcase(str(r.path.absolute()))
        if key not in seen:
            seen.add(key)
            unique.append(r)
    return unique


def _enterprise_dirs() -> list[Path]:
    if os.name == "nt":
        base = os.environ.get("PROGRAMDATA")  # env var names are case-insensitive on Windows
        return [Path(base) / "ClaudeCode"] if base else []
    if sys.platform == "darwin":
        return [Path("/Library/Application Support/ClaudeCode")]
    return [Path("/etc/claude-code")]


def _project_chain(start: Path) -> list[Path]:
    chain: list[Path] = []
    cur = start
    while True:
        chain.append(cur)
        if (cur / ".git").exists() or cur.parent == cur:
            break
        cur = cur.parent
    return chain


def _plugin_roots(plugins_dir: Path, max_depth: int) -> list[Root]:
    """Find ``<plugin>/skills`` directories under ``~/.claude/plugins`` (cache and marketplaces)."""
    out: list[Root] = []
    if not plugins_dir.is_dir():
        return out
    for manifest in _bounded_glob(plugins_dir, ".claude-plugin", max_depth):
        plugin_dir = manifest.parent
        skills = plugin_dir / "skills"
        if not skills.is_dir():
            continue
        name, version = plugin_dir.name, None
        pj = manifest / "plugin.json"
        if pj.is_file():
            try:
                data = read_json(pj)
                if isinstance(data, dict):
                    name = str(data.get("name") or name)
                    version = str(data["version"]) if data.get("version") else None
            except (OSError, ValueError):
                pass
        out.append(Root(skills, SourceKind.PLUGIN, plugin=name, plugin_version=version))
    return out


def _bounded_glob(base: Path, dirname: str, max_depth: int) -> list[Path]:
    found: list[Path] = []
    stack: list[tuple[Path, int]] = [(base, 0)]
    seen: set[str] = set()
    while stack:
        cur, depth = stack.pop()
        try:
            real = os.path.realpath(cur)
            if real in seen:
                continue
            seen.add(real)
            entries = list(os.scandir(cur))
        except OSError:
            continue
        for e in entries:
            if not e.is_dir(follow_symlinks=False):
                continue
            p = Path(e.path)
            if e.name == dirname:
                found.append(p)
            elif depth < max_depth and not e.name.startswith(".") and e.name != "node_modules":
                stack.append((p, depth + 1))
    return sorted(found)


# ------------------------------------------------------------------ scanning


class _Index:
    """Metadata cache keyed by real SKILL.md path + mtime + size."""

    def __init__(self, path: Path | None) -> None:
        self.path = path
        self.entries: dict[str, dict[str, Any]] = {}
        self.dirty = False
        if path and path.is_file():
            try:
                data = read_json(path)
                if isinstance(data, dict) and data.get("version") == INDEX_VERSION:
                    self.entries = data.get("entries", {})
            except (OSError, ValueError):
                self.entries = {}

    def get(self, key: str, mtime_ns: int, size: int) -> dict[str, Any] | None:
        e = self.entries.get(key)
        if e and e.get("mtime_ns") == mtime_ns and e.get("size") == size:
            return e
        return None

    def put(self, key: str, value: dict[str, Any]) -> None:
        self.entries[key] = value
        self.dirty = True

    def save(self) -> None:
        if self.path and self.dirty:
            write_json(self.path, {"version": INDEX_VERSION, "entries": self.entries})


def discover(cfg: Config, use_cache: bool = True, extra_roots: list[Root] | None = None) -> DiscoveryResult:
    t0 = time.perf_counter()
    roots = default_roots(cfg) + list(extra_roots or [])
    index = _Index(cfg.state_dir / "cache" / "discovery-index.json" if use_cache else None)
    diags: list[Diagnostic] = []
    skills: list[SkillRecord] = []
    seen_real: dict[str, SkillRecord] = {}
    hits = 0
    for root in roots:
        if not root.path.is_dir():
            continue
        for skill_dir in _candidate_dirs(root.path, cfg.max_depth, diags):
            if _excluded(skill_dir, cfg.exclude):
                continue
            rec, hit = _scan_skill(skill_dir, root, cfg, index, diags)
            hits += hit
            if rec is None:
                continue
            real = os.path.normcase(os.path.realpath(rec.skill_md))
            if real in seen_real:
                prev = seen_real[real]
                diags.append(info("SF130", f"skill '{rec.name}' reachable from two locations; "
                                           f"keeping {prev.directory}", str(rec.directory)))
                continue
            seen_real[real] = rec
            skills.append(rec)
    _resolve_duplicates(skills, diags)
    _classify_trust(skills, cfg)
    index.save()
    return DiscoveryResult(skills, diags, roots, (time.perf_counter() - t0) * 1000.0, hits)


def _candidate_dirs(root: Path, max_depth: int, diags: list[Diagnostic]) -> list[Path]:
    """Directories under ``root`` that contain a SKILL.md (skill dirs are not descended into)."""
    out: list[Path] = []
    stack: list[tuple[Path, int, frozenset[str]]] = [(root, 0, frozenset())]
    while stack:
        cur, depth, ancestors = stack.pop()
        real = os.path.normcase(os.path.realpath(cur))
        if real in ancestors:
            diags.append(warning("SF131", "symlink loop detected; skipping", str(cur)))
            continue
        try:
            entries = sorted(os.scandir(cur), key=lambda e: e.name)
        except OSError as exc:
            diags.append(warning("SF132", f"cannot list directory: {exc.strerror}", str(cur)))
            continue
        for e in entries:
            p = Path(e.path)
            try:
                is_dir = e.is_dir(follow_symlinks=True)
            except OSError:
                is_dir = False
            if e.is_symlink() and not p.exists():
                diags.append(warning("SF133", "broken symlink", str(p)))
                continue
            if not is_dir or e.name.startswith(".") or e.name in {"node_modules", "__pycache__"}:
                continue
            if (p / "SKILL.md").is_file():
                out.append(p)
            elif depth < max_depth:
                stack.append((p, depth + 1, ancestors | {real}))
    return sorted(out)


def _excluded(path: Path, patterns: list[str]) -> bool:
    s = path.as_posix()
    return any(fnmatch.fnmatch(s, pat) or fnmatch.fnmatch(path.name, pat) for pat in patterns)


def _scan_skill(skill_dir: Path, root: Root, cfg: Config, index: _Index,
                diags: list[Diagnostic]) -> tuple[SkillRecord | None, int]:
    md = skill_dir / "SKILL.md"
    loc = str(md)
    try:
        st = md.stat()
    except OSError as exc:
        diags.append(warning("SF134", f"cannot stat SKILL.md: {exc.strerror}", loc))
        return None, 0
    if st.st_size > cfg.max_skill_md_bytes:
        diags.append(error("SF135", f"SKILL.md is {st.st_size} bytes (limit {cfg.max_skill_md_bytes}); "
                                    "skipped", loc))
        return None, 0
    real = os.path.realpath(md)
    key = os.path.normcase(real)
    cached = index.get(key, st.st_mtime_ns, st.st_size)
    hit = 0
    if cached is not None:
        fm = cached["frontmatter"]
        body_offset = cached["body_offset"]
        sha = cached["sha256"]
        flags = cached["injection_flags"]
        own_diags = [_diag_from_dict(d) for d in cached["diagnostics"]]
        hit = 1
    else:
        raw = md.read_bytes()
        sha = sha256_bytes(raw)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            diags.append(error("SF136", "SKILL.md is not valid UTF-8", loc))
            return None, 0
        parsed, body_offset, own_diags = split_frontmatter(text, loc)
        fm = parsed or {}
        if parsed is not None:
            own_diags += validate_frontmatter(parsed, skill_dir.name, loc)
        flags = [f"{f.rule}: {f.excerpt}" for f in scan_text(text)]
        index.put(key, {"mtime_ns": st.st_mtime_ns, "size": st.st_size, "frontmatter": _jsonable(fm),
                        "body_offset": body_offset, "sha256": sha, "injection_flags": flags,
                        "diagnostics": [d.to_dict() for d in own_diags]})
    name = fm.get("name") if isinstance(fm.get("name"), str) else skill_dir.name
    symlink_target = None
    if skill_dir.is_symlink() or not is_within(skill_dir, root.path):
        symlink_target = Path(os.path.realpath(skill_dir))
    try:
        listing = sorted(os.listdir(skill_dir))
    except OSError:
        listing = []
    meta = fm.get("metadata") if isinstance(fm.get("metadata"), dict) else {}
    version = str(meta.get("version")) if meta.get("version") is not None else root.plugin_version
    rec = SkillRecord(
        name=str(name), directory=skill_dir, skill_md=md, source=root.kind, root=root.path,
        frontmatter=fm, body_offset=body_offset, content_sha256=sha, size=st.st_size,
        mtime_ns=st.st_mtime_ns, symlink_target=symlink_target, plugin=root.plugin, version=version,
        has_scripts=(skill_dir / "scripts").is_dir(), has_manifest=(skill_dir / MANIFEST_FILENAME).is_file(),
        top_level_files=listing[:50], injection_flags=list(flags), diagnostics=list(own_diags),
    )
    if symlink_target is not None:
        rec.diagnostics.append(info("SF137", f"skill directory is a symlink to {symlink_target}", loc))
    return rec, hit


def _resolve_duplicates(skills: list[SkillRecord], diags: list[Diagnostic]) -> None:
    by_name: dict[str, list[SkillRecord]] = {}
    for s in skills:
        by_name.setdefault(s.qualified_name, []).append(s)
    for qname, group in by_name.items():
        if len(group) < 2:
            continue
        group.sort(key=lambda r: (PRECEDENCE[r.source], str(r.directory)))
        winner = group[0]
        for loser in group[1:]:
            loser.shadowed_by = str(winner.directory)
            same = loser.content_sha256 == winner.content_sha256
            diags.append(warning(
                "SF138", f"duplicate skill name '{qname}' ({loser.source.value}) shadowed by "
                         f"{winner.source.value} skill at {winner.directory}"
                         + (" (identical content)" if same else " (different content)"),
                str(loser.directory)))


def _classify_trust(skills: list[SkillRecord], cfg: Config) -> None:
    for s in skills:
        if s.injection_flags or any(d.code in {"SF101", "SF102", "SF104", "SF105", "SF106"}
                                    for d in s.diagnostics):
            s.trust = Trust.UNTRUSTED
            continue
        pinned = cfg.trusted_skills.get(s.name) or cfg.trusted_skills.get(s.qualified_name)
        pin_ok = bool(pinned) and pinned in ("*", s.content_sha256)
        if pin_ok or any(is_within(s.directory, d) for d in cfg.trusted_dirs):
            s.trust = Trust.TRUSTED
        else:
            s.trust = Trust.UNVERIFIED
        if pinned and pinned not in ("*", s.content_sha256):
            s.diagnostics.append(warning("SF139", "pinned hash does not match current SKILL.md; "
                                                  "treating as unverified", str(s.skill_md)))


def _jsonable(obj: Any) -> Any:
    return json.loads(json.dumps(obj, default=str))


def _diag_from_dict(d: dict[str, Any]) -> Diagnostic:
    from skillfusion.diagnostics import Severity

    return Diagnostic(d["code"], Severity(d["severity"]), d["message"], d.get("location"), d.get("hint"),
                      d.get("data", {}))
