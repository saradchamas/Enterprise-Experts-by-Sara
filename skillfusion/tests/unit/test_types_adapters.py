import json

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from skillfusion.adapters.builtin import (
    csv_to_records,
    default_adapters,
    findings_to_markdown,
    json_to_markdown,
    markdown_to_outline,
)
from skillfusion.adapters.registry import Adapter, AdapterError
from skillfusion.contracts.types import DEFAULT_TYPES, ArtifactType, TypeRef, TypeRegistry
from skillfusion.contracts.validate import validate_artifact_value

T = DEFAULT_TYPES


def test_subtyping_lattice():
    assert T.is_subtype("research.findings.validated", "research.findings")
    assert T.is_subtype("research.findings", "application.json")
    assert T.is_subtype("code.source", "fs.directory")
    assert not T.is_subtype("research.findings", "research.findings.validated")
    assert not T.is_subtype("text.csv", "table.records")
    assert T.is_subtype("text.topic", "any")


def test_versioned_refs():
    assert TypeRef.parse("research.findings@1") == TypeRef("research.findings", 1)
    assert T.is_subtype("research.findings@1", "research.findings")
    assert T.version_conflict("research.findings@2", "research.findings@1")
    assert not T.is_subtype("research.findings@2", "research.findings@1")
    with pytest.raises(ValueError):
        TypeRef.parse("Bad Type")


def test_schema_inheritance_and_validation():
    assert T.schema_for("research.findings.validated") is not None
    good = {"topic": "t", "findings": [{"claim": "c", "source_ids": ["S1"]}], "sources": [{"id": "S1", "title": "x"}]}
    assert validate_artifact_value(good, "research.findings", T) == []
    assert validate_artifact_value({"topic": "t"}, "research.findings", T)
    assert validate_artifact_value("anything", "text.plain", T) == []


def test_registry_rejects_unknown_parent():
    reg = TypeRegistry()
    with pytest.raises(ValueError):
        reg.register(ArtifactType("x.y", "nope", "text/plain"))


def test_adapter_chain_prefers_non_lossy():
    reg = default_adapters()
    chain = reg.chain("text.csv", "table.records")
    assert [a.name for a in chain] == ["csv-to-records"]
    assert reg.chain("research.findings.validated", "presentation.outline", allow_lossy=False) is None
    lossy = reg.chain("research.findings.validated", "presentation.outline", allow_lossy=True)
    assert [a.name for a in lossy] == ["findings-to-markdown", "markdown-to-outline"]
    assert reg.chain("research.findings", "research.findings") == []
    assert reg.chain("application.pdf", "table.records", allow_lossy=True) is None


def test_adapter_registration_validation():
    reg = default_adapters()
    with pytest.raises(ValueError):
        reg.register(Adapter("csv-to-records", "text.csv", "table.records", lambda v: v))
    with pytest.raises(ValueError):
        reg.register(Adapter("bad", "text.csv", "not.a.type", lambda v: v))


def test_csv_adapter_preserves_exact_values():
    out = csv_to_records("a,b,c\n1,2.50,x\n-3,0.10,\n")
    assert out["columns"] == ["a", "b", "c"]
    assert out["rows"][0] == {"a": 1, "b": "2.50", "c": "x"}
    assert out["rows"][1]["c"] is None
    with pytest.raises(AdapterError):
        csv_to_records("a,a\n1,2\n")
    with pytest.raises(AdapterError):
        csv_to_records("")


def test_markdown_to_outline_never_invents_title():
    with pytest.raises(AdapterError):
        markdown_to_outline("## Section\n- point\n")
    out = markdown_to_outline("# T\n\n## A\n- one\n1. two\n## B\ntext\n")
    assert out == {"title": "T", "slides": [{"title": "A", "bullets": ["one", "two"]},
                                            {"title": "B", "bullets": ["text"]}]}


def test_findings_adapter_keeps_citations():
    md = findings_to_markdown({"topic": "T", "findings": [{"claim": "C", "source_ids": ["S1", "S2"]}],
                               "sources": [{"id": "S1", "title": "one"}, {"id": "S2", "title": "two", "url": "u"}]})
    assert "C [S1][S2]" in md and "[S2] two <u>" in md
    with pytest.raises(AdapterError):
        findings_to_markdown({"topic": "T"})


json_values = st.recursive(
    st.none() | st.booleans() | st.integers() | st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=20),
    lambda children: st.lists(children, max_size=4) | st.dictionaries(st.text(min_size=1, max_size=8), children, max_size=4),
    max_leaves=20)


@settings(max_examples=150, deadline=None)
@given(json_values)
def test_json_to_markdown_preserves_every_scalar(value):
    md = json_to_markdown(value)
    def scalars(v):
        if isinstance(v, dict):
            for k, x in v.items():
                yield str(k)
                yield from scalars(x)
        elif isinstance(v, list):
            for x in v:
                yield from scalars(x)
        else:
            yield "null" if v is None else str(v)
    for s in scalars(value):
        assert s in md


@settings(max_examples=100, deadline=None)
@given(st.lists(st.tuples(st.integers(-10**6, 10**6), st.decimals(min_value=-1000, max_value=1000, places=2,
                                                                   allow_nan=False, allow_infinity=False)),
                min_size=1, max_size=20))
def test_csv_roundtrip_property(rows):
    text = "n,d\n" + "".join(f"{a},{b}\n" for a, b in rows)
    out = csv_to_records(text)
    assert len(out["rows"]) == len(rows)
    for r, (a, b) in zip(out["rows"], rows):
        assert r["n"] == a
        assert str(r["d"]) == str(b)
    json.dumps(out)
