"""Artifact type lattice.

Every value that flows between workflow steps has an *artifact type*. Types form a
single-inheritance tree (``research.findings.validated`` is a ``research.findings`` is an
``application.json``) so the compiler can decide compatibility structurally.

Type references may carry a major version: ``research.findings@1``. A producer and a
consumer are compatible only if the major versions agree (minor changes must be additive).
Structured (JSON) types carry a JSON Schema used to validate artifacts at runtime.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_REF_RE = re.compile(r"^(?P<name>[a-z][a-z0-9]*(?:[.\-][a-z0-9]+)*)(?:@(?P<major>\d+))?$")


@dataclass(frozen=True)
class TypeRef:
    name: str
    major: int | None = None

    @classmethod
    def parse(cls, ref: str) -> TypeRef:
        m = _REF_RE.match(ref.strip())
        if not m:
            raise ValueError(f"invalid artifact type reference {ref!r}")
        major = m.group("major")
        return cls(m.group("name"), int(major) if major else None)

    def __str__(self) -> str:
        return f"{self.name}@{self.major}" if self.major is not None else self.name


@dataclass
class ArtifactType:
    name: str
    parent: str | None
    media_type: str
    description: str = ""
    version: int = 1
    schema: dict[str, Any] | None = None
    storage: str = "json"  # json | text | file | directory
    extension: str = ".json"
    keywords: list[str] = field(default_factory=list)


def _obj(props: dict[str, Any], required: list[str], extra: bool = True) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": extra}


_SOURCE = _obj({"id": {"type": "string", "minLength": 1}, "title": {"type": "string"},
                "url": {"type": "string"}}, ["id", "title"])
_FINDING = _obj({"claim": {"type": "string", "minLength": 1},
                 "source_ids": {"type": "array", "items": {"type": "string"}}}, ["claim", "source_ids"])
_RECORDS = _obj({"columns": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                 "rows": {"type": "array", "items": {"type": "object"}}}, ["columns", "rows"])
_ISSUE = _obj({"id": {"type": "string"}, "file": {"type": "string"}, "line": {"type": "integer"},
               "rule": {"type": "string"}, "message": {"type": "string"}, "fixable": {"type": "boolean"}},
              ["id", "file", "line", "rule", "message"])

BUILTIN_TYPES: list[ArtifactType] = [
    ArtifactType("any", None, "application/octet-stream", "Top type", storage="file", extension=""),
    # --- text family
    ArtifactType("text.plain", "any", "text/plain", "Plain text", storage="text", extension=".txt"),
    ArtifactType("text.topic", "text.plain", "text/plain", "A research topic or question", storage="text",
                 extension=".txt", keywords=["topic", "subject", "question"]),
    ArtifactType("text.brief", "text.plain", "text/plain", "A content brief", storage="text",
                 extension=".txt", keywords=["brief"]),
    ArtifactType("text.content", "text.plain", "text/plain", "Authored prose content (source language)",
                 storage="text", extension=".txt", keywords=["content", "article", "copy"]),
    ArtifactType("text.translation", "text.plain", "text/plain", "Translated prose", storage="text",
                 extension=".txt", keywords=["translation"]),
    ArtifactType("text.markdown", "text.plain", "text/markdown", "Markdown text", storage="text",
                 extension=".md", keywords=["markdown"]),
    ArtifactType("document.markdown", "text.markdown", "text/markdown",
                 "Structured document/report in Markdown (title + sections)", storage="text",
                 extension=".md", keywords=["report", "document", "write-up"]),
    ArtifactType("code.review.summary", "text.markdown", "text/markdown", "Code review summary",
                 storage="text", extension=".md", keywords=["summary", "review"]),
    ArtifactType("presentation.slides", "text.markdown", "text/markdown",
                 "Slide deck in Marp-compatible Markdown", storage="text", extension=".slides.md",
                 keywords=["presentation", "slides", "deck"]),
    ArtifactType("text.html", "text.plain", "text/html", "HTML document", storage="text", extension=".html"),
    ArtifactType("content.bilingual", "text.html", "text/html",
                 "Bilingual HTML document with per-section lang/dir attributes", storage="text",
                 extension=".html", keywords=["bilingual", "multilingual"]),
    ArtifactType("text.csv", "text.plain", "text/csv", "Comma-separated values", storage="text",
                 extension=".csv", keywords=["csv"]),
    # --- binary
    ArtifactType("application.pdf", "any", "application/pdf", "PDF document", storage="file",
                 extension=".pdf", keywords=["pdf"]),
    # --- filesystem references
    ArtifactType("fs.file", "any", "inode/file", "Reference to a local file", storage="file", extension=""),
    ArtifactType("fs.directory", "any", "inode/directory", "Reference to a local directory",
                 storage="directory", extension=""),
    ArtifactType("code.source", "fs.directory", "inode/directory", "Source code directory",
                 storage="directory", extension="", keywords=["code", "repository", "source"]),
    ArtifactType("code.patched", "fs.directory", "inode/directory",
                 "Patched copy of a source tree (sandboxed)", storage="directory", extension=""),
    # --- JSON family
    ArtifactType("application.json", "any", "application/json", "Any JSON value"),
    ArtifactType("research.findings", "application.json", "application/json",
                 "Research findings with citations",
                 schema=_obj({"topic": {"type": "string"},
                              "findings": {"type": "array", "items": _FINDING, "minItems": 1},
                              "sources": {"type": "array", "items": _SOURCE, "minItems": 1}},
                             ["topic", "findings", "sources"]),
                 keywords=["research", "findings", "evidence", "citations"]),
    ArtifactType("research.findings.validated", "research.findings", "application/json",
                 "Findings whose citations were checked against their sources",
                 schema=_obj({"topic": {"type": "string"},
                              "findings": {"type": "array", "items": _FINDING, "minItems": 1},
                              "sources": {"type": "array", "items": _SOURCE, "minItems": 1},
                              "validation": {"type": "object"}},
                             ["topic", "findings", "sources", "validation"]),
                 keywords=["validated", "verified evidence"]),
    ArtifactType("presentation.outline", "application.json", "application/json", "Slide outline",
                 schema=_obj({"title": {"type": "string"},
                              "slides": {"type": "array", "minItems": 1, "items": _obj(
                                  {"title": {"type": "string"},
                                   "bullets": {"type": "array", "items": {"type": "string"}}},
                                  ["title", "bullets"])}}, ["title", "slides"]),
                 keywords=["outline"]),
    ArtifactType("table.records", "application.json", "application/json", "Tabular records",
                 schema=_RECORDS, keywords=["table", "records", "rows"]),
    ArtifactType("table.records.validated", "table.records", "application/json",
                 "Tabular records that passed data validation",
                 schema=_obj({"columns": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                              "rows": {"type": "array", "items": {"type": "object"}},
                              "validation": {"type": "object"}}, ["columns", "rows", "validation"])),
    ArtifactType("analysis.metrics", "application.json", "application/json",
                 "Computed metrics (exact decimal strings)",
                 schema=_obj({"metrics": {"type": "object"}, "row_count": {"type": "integer"}},
                             ["metrics", "row_count"]),
                 keywords=["analysis", "metrics", "statistics"]),
    ArtifactType("code.findings", "application.json", "application/json", "Static-analysis findings",
                 schema=_obj({"issues": {"type": "array", "items": _ISSUE}, "files_scanned": {"type": "integer"}},
                             ["issues", "files_scanned"]), keywords=["issues", "problems", "lint"]),
    ArtifactType("code.issues.classified", "code.findings", "application/json",
                 "Findings with severity and fixability classification",
                 schema=_obj({"issues": {"type": "array", "items": _ISSUE}, "files_scanned": {"type": "integer"},
                              "classification": {"type": "object"}},
                             ["issues", "files_scanned", "classification"])),
    ArtifactType("test.report", "application.json", "application/json", "Test run report",
                 schema=_obj({"passed": {"type": "boolean"}, "ran": {"type": "integer"},
                              "failures": {"type": "integer"}, "command": {"type": "array"}},
                             ["passed", "ran", "failures"]), keywords=["tests", "test results"]),
    ArtifactType("translation.reviewed", "application.json", "application/json",
                 "Source/translation pair with fidelity review",
                 schema=_obj({"source": {"type": "string"}, "translation": {"type": "string"},
                              "source_lang": {"type": "string"}, "target_lang": {"type": "string"},
                              "review": {"type": "object"}},
                             ["source", "translation", "source_lang", "target_lang", "review"])),
    ArtifactType("data.secrets-report", "application.json", "application/json",
                 "Inventory of locally stored credentials (values masked)",
                 schema=_obj({"entries": {"type": "array"}}, ["entries"])),
    ArtifactType("delivery.receipt", "application.json", "application/json", "Delivery receipt",
                 schema=_obj({"delivered": {"type": "boolean"}}, ["delivered"])),
]


class TypeRegistry:
    def __init__(self, types: list[ArtifactType] | None = None) -> None:
        self._types: dict[str, ArtifactType] = {}
        for t in types if types is not None else BUILTIN_TYPES:
            self.register(t)

    def register(self, t: ArtifactType) -> None:
        if t.parent is not None and t.parent not in self._types:
            raise ValueError(f"type {t.name!r}: unknown parent {t.parent!r}")
        self._types[t.name] = t

    def get(self, name: str) -> ArtifactType | None:
        return self._types.get(TypeRef.parse(name).name if "@" in name else name)

    def __contains__(self, name: str) -> bool:
        try:
            return self.get(name) is not None
        except ValueError:
            return False

    def names(self) -> list[str]:
        return sorted(self._types)

    def ancestors(self, name: str) -> list[str]:
        """``name`` followed by its ancestors up to ``any``."""
        chain: list[str] = []
        cur = self.get(name)
        while cur is not None:
            chain.append(cur.name)
            cur = self._types.get(cur.parent) if cur.parent else None
        return chain

    def is_subtype(self, sub: str, sup: str) -> bool:
        a, b = TypeRef.parse(sub), TypeRef.parse(sup)
        if a.name not in self._types or b.name not in self._types:
            return False
        if b.name not in self.ancestors(a.name):
            return False
        return a.major is None or b.major is None or a.major == b.major

    def version_conflict(self, sub: str, sup: str) -> bool:
        a, b = TypeRef.parse(sub), TypeRef.parse(sup)
        return a.major is not None and b.major is not None and a.major != b.major

    def schema_for(self, name: str) -> dict[str, Any] | None:
        """The most specific schema along the ancestor chain."""
        for n in self.ancestors(name):
            t = self._types[n]
            if t.schema is not None:
                return t.schema
        return None

    def to_dict(self) -> list[dict[str, Any]]:
        return [{"name": t.name, "parent": t.parent, "media_type": t.media_type, "version": t.version,
                 "description": t.description, "storage": t.storage, "has_schema": t.schema is not None}
                for t in self._types.values()]


DEFAULT_TYPES = TypeRegistry()
