"""Content-addressed artifact storage for a run."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from skillfusion.contracts.types import TypeRegistry
from skillfusion.util import is_within, safe_join, sha256_bytes, sha256_file


@dataclass
class ArtifactRef:
    id: str
    type: str
    path: str
    sha256: str
    produced_by: str
    storage: str
    sensitivity: str = "internal"
    provenance: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "type": self.type, "path": self.path, "sha256": self.sha256,
                "produced_by": self.produced_by, "storage": self.storage, "sensitivity": self.sensitivity,
                "provenance": self.provenance}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> ArtifactRef:
        return cls(d["id"], d["type"], d["path"], d["sha256"], d["produced_by"], d["storage"],
                   d.get("sensitivity", "internal"), list(d.get("provenance", [])))


def dir_digest(path: Path) -> str:
    parts: list[str] = []
    for p in sorted(path.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            parts.append(f"{p.relative_to(path).as_posix()}:{sha256_file(p)}")
    return sha256_bytes("\n".join(parts).encode("utf-8"))


class ArtifactStore:
    def __init__(self, run_dir: Path, types: TypeRegistry) -> None:
        self.run_dir = run_dir
        self.dir = run_dir / "artifacts"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.types = types

    def _storage(self, type_name: str) -> tuple[str, str]:
        t = self.types.get(type_name)
        if t is None:
            return "file", ""
        return t.storage, t.extension

    def put(self, node_id: str, port: str, type_name: str, value: Any, sensitivity: str,
            provenance: list[dict[str, Any]]) -> ArtifactRef:
        storage, ext = self._storage(type_name)
        aid = f"{node_id}.{port}"
        fname = f"{node_id}__{port}{ext or ''}"
        target = safe_join(self.dir, fname)
        if storage == "json":
            data = json.dumps(value, indent=2, ensure_ascii=False, sort_keys=False).encode("utf-8")
            target.write_bytes(data)
            digest = sha256_bytes(data)
            path = target
        elif storage == "text":
            if not isinstance(value, str):
                raise TypeError(f"{aid}: expected text for {type_name}, got {type(value).__name__}")
            data = value.encode("utf-8")
            target.write_bytes(data)
            digest = sha256_bytes(data)
            path = target
        elif storage == "directory":
            src = Path(value)
            if not src.is_dir():
                raise TypeError(f"{aid}: expected a directory for {type_name}")
            path = src.resolve()
            digest = dir_digest(path)
        else:
            fsrc = Path(value) if not isinstance(value, bytes) else None
            if fsrc is None:
                assert isinstance(value, bytes)
                target.write_bytes(value)
                path = target
            elif is_within(fsrc, self.run_dir):
                path = fsrc.resolve()
            else:
                shutil.copy2(fsrc, target)
                path = target
            digest = sha256_file(path)
        return ArtifactRef(aid, type_name, str(path), digest, node_id, storage, sensitivity, provenance)

    def load(self, ref: ArtifactRef) -> Any:
        p = Path(ref.path)
        if ref.storage == "json":
            return json.loads(p.read_text("utf-8"))
        if ref.storage == "text":
            return p.read_text("utf-8")
        return p

    def verify(self, ref: ArtifactRef) -> bool:
        p = Path(ref.path)
        if not p.exists():
            return False
        if ref.storage == "directory":
            return dir_digest(p) == ref.sha256
        return sha256_file(p) == ref.sha256
