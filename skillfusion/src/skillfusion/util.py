"""Small, dependency-free helpers: hashing, safe paths, JSON I/O, secret redaction."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any


class UnsafePathError(ValueError):
    """Raised when a path would escape its permitted base directory."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path, chunk: int = 1 << 16) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def sha256_json(obj: Any) -> str:
    return sha256_bytes(canonical_json(obj).encode("utf-8"))


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def safe_join(base: Path, *parts: str) -> Path:
    """Join ``parts`` under ``base`` and guarantee the result stays inside ``base``.

    Absolute components, drive letters and ``..`` traversal are rejected. Works the
    same on Windows and POSIX because it compares fully resolved paths.
    """
    base_resolved = base.resolve()
    for part in parts:
        if not part or part.strip() != part:
            raise UnsafePathError(f"empty or padded path component: {part!r}")
        p = Path(part)
        if p.is_absolute() or p.drive or p.anchor:
            raise UnsafePathError(f"absolute path component not allowed: {part!r}")
        if any(seg == ".." for seg in p.parts):
            raise UnsafePathError(f"path traversal not allowed: {part!r}")
        if "\x00" in part:
            raise UnsafePathError("NUL byte in path component")
        # Portable strictness: reject Windows separators and drive prefixes on every OS, so a
        # manifest that is safe on Linux cannot become a traversal on Windows.
        if "\\" in part or (len(part) >= 2 and part[1] == ":") or part.startswith(("/", "~")):
            raise UnsafePathError(f"non-portable path component: {part!r}")
    candidate = base_resolved.joinpath(*parts).resolve()
    if not is_within(candidate, base_resolved):
        raise UnsafePathError(f"{candidate} escapes {base_resolved}")
    return candidate


def is_within(path: Path, base: Path) -> bool:
    try:
        path.resolve().relative_to(base.resolve())
    except ValueError:
        return False
    return True


def atomic_write_text(path: Path, text: str) -> None:
    """Write text atomically (temp file + replace) so checkpoints are never torn."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".sf-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def write_json(path: Path, obj: Any) -> None:
    atomic_write_text(path, json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=False, default=str) + "\n")


def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


# --------------------------------------------------------------------------- redaction

_SECRET_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),                     # AWS access key id
    re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_\-]{16,}\b"),          # API-style secret keys
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),                     # GitHub tokens
    re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}\b"),                  # Slack tokens
    re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\b"),  # JWT
]
_KV_SECRET = re.compile(
    r"(?i)\b([A-Z0-9_\-]*(?:password|passwd|secret|token|api[_\-]?key|private[_\-]?key|auth)[A-Z0-9_\-]*)"
    r"(\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;]+)"
)
REDACTED = "[REDACTED]"


def redact(text: str) -> str:
    """Replace likely secrets with ``[REDACTED]``. Conservative: prefers over-redaction."""
    out = text
    for pat in _SECRET_PATTERNS:
        out = pat.sub(REDACTED, out)
    out = _KV_SECRET.sub(lambda m: f"{m.group(1)}{m.group(2)}{REDACTED}", out)
    return out


def redact_obj(obj: Any) -> Any:
    if isinstance(obj, str):
        return redact(obj)
    if isinstance(obj, dict):
        return {k: (REDACTED if _looks_secret_key(str(k)) else redact_obj(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact_obj(v) for v in obj]
    return obj


def _looks_secret_key(key: str) -> bool:
    k = key.lower()
    return any(s in k for s in ("password", "passwd", "secret", "token", "api_key", "apikey", "private_key"))
