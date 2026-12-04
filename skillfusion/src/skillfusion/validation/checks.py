"""Post-execution validation and named acceptance checks.

Each check returns ``passed``, ``failed`` or ``not_run`` (when its precondition - usually an
artifact - is absent). A check that did not run is never reported as passed.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import Any

from skillfusion.compiler.ir import Workflow
from skillfusion.contracts.types import TypeRegistry
from skillfusion.contracts.validate import validate_artifact_value
from skillfusion.runtime.artifacts import ArtifactRef, ArtifactStore

Result = tuple[str, str]  # (status, detail)


class _Ctx:
    def __init__(self, wf: Workflow, states: dict[str, Any], outputs: dict[str, ArtifactRef],
                 store: ArtifactStore, types: TypeRegistry, trace: Path) -> None:
        self.wf, self.states, self.outputs = wf, states, outputs
        self.store, self.types, self.trace = store, types, trace

    def artifacts_of_type(self, type_name: str) -> list[ArtifactRef]:
        out = []
        for st in self.states.values():
            for d in st.outputs.values():
                ref = ArtifactRef.from_dict(d)
                if self.types.is_subtype(ref.type, type_name):
                    out.append(ref)
        return out

    def events(self) -> list[dict[str, Any]]:
        if not self.trace.is_file():
            return []
        return [json.loads(line) for line in self.trace.read_text("utf-8").splitlines() if line.strip()]


def _outputs_exist(c: _Ctx) -> Result:
    bypassed = [n for n, ref in c.wf.outputs.items()
                if getattr(c.states.get(ref.split(".", 1)[0]), "status", "") == "bypassed"]
    missing = [n for n in c.wf.outputs if n not in c.outputs and n not in bypassed]
    gone = [n for n, r in c.outputs.items() if not Path(r.path).exists()]
    if missing or gone:
        return "failed", f"missing outputs: {missing + gone}"
    if bypassed and not c.outputs:
        return "not_run", f"every output was bypassed by a condition: {bypassed}"
    note = f"; bypassed by condition: {bypassed}" if bypassed else ""
    return "passed", f"{len(c.outputs)} outputs present{note}"


def _schemas_valid(c: _Ctx) -> Result:
    bad = []
    checked = 0
    for name, ref in c.outputs.items():
        if ref.storage != "json":
            continue
        checked += 1
        errs = validate_artifact_value(c.store.load(ref), ref.type, c.types)
        if errs:
            bad.append(f"{name}: {errs[0]}")
    if bad:
        return "failed", "; ".join(bad)
    return "passed", f"{checked} JSON outputs validated" if checked else "no JSON outputs (text/binary only)"


def _provenance_consistent(c: _Ctx) -> Result:
    problems = []
    for nid, st in c.states.items():
        for d in st.outputs.values():
            ref = ArtifactRef.from_dict(d)
            if ref.produced_by != nid:
                problems.append(f"{ref.id} claims producer {ref.produced_by}")
            if not c.store.verify(ref):
                problems.append(f"{ref.id} hash mismatch")
            if not ref.provenance or ref.provenance[-1].get("step") != nid:
                problems.append(f"{ref.id} provenance chain does not end at {nid}")
    return ("failed", "; ".join(problems[:5])) if problems else ("passed", "hashes and producer chain consistent")


def _citations_preserved(c: _Ctx) -> Result:
    finds = c.artifacts_of_type("research.findings")
    docs = c.artifacts_of_type("document.markdown")
    if not finds or not docs:
        return "not_run", "needs research.findings and document.markdown artifacts"
    ids = {s["id"] for f in finds for s in c.store.load(f)["sources"]}
    missing = []
    for d in docs:
        text = c.store.load(d)
        missing += [f"{d.id}:{i}" for i in sorted(ids) if f"[{i}]" not in text]
    slides = c.artifacts_of_type("presentation.slides")
    for s in slides:
        text = c.store.load(s)
        missing += [f"{s.id}:{i}" for i in sorted(ids) if f"[{i}]" not in text]
    if missing:
        return "failed", f"citations lost: {missing[:10]}"
    return "passed", f"{len(ids)} source ids present in {len(docs) + len(slides)} documents"


def _values_preserved(c: _Ctx) -> Result:
    mets = c.artifacts_of_type("analysis.metrics")
    docs = c.artifacts_of_type("document.markdown")
    if not mets or not docs:
        return "not_run", "needs analysis.metrics and document.markdown artifacts"
    missing = []
    total = 0
    for m in mets:
        data = c.store.load(m)
        values = [v for stats in data["metrics"].values() for v in stats.values()]
        values += list((data.get("groups") or {}).get("totals", {}).values())
        for d in docs:
            text = c.store.load(d)
            for v in values:
                total += 1
                if str(v) not in text:
                    missing.append(str(v))
    if missing:
        return "failed", f"values not found verbatim in report: {missing[:10]}"
    return "passed", f"{total} computed values appear verbatim"


def _unicode_nfc(c: _Ctx) -> Result:
    refs = [r for r in c.outputs.values() if r.storage == "text"]
    if not refs:
        return "not_run", "no text outputs"
    for r in refs:
        text = c.store.load(r)
        if unicodedata.normalize("NFC", text) != text:
            return "failed", f"{r.id} is not NFC-normalised"
        if "�" in text:
            return "failed", f"{r.id} contains U+FFFD replacement characters"
        Path(r.path).read_bytes().decode("utf-8")
    return "passed", f"{len(refs)} text outputs are valid UTF-8, NFC, no replacement characters"


def _rtl_markup(c: _Ctx) -> Result:
    refs = c.artifacts_of_type("content.bilingual")
    if not refs:
        return "not_run", "no bilingual document"
    for r in refs:
        html = c.store.load(r)
        if not re.search(r'<section lang="ar" dir="rtl">', html):
            return "failed", "Arabic section lacks lang=\"ar\" dir=\"rtl\""
        if not re.search(r'<section lang="en" dir="ltr">', html):
            return "failed", "English section lacks lang=\"en\" dir=\"ltr\""
        if '<meta charset="utf-8">' not in html:
            return "failed", "missing UTF-8 charset declaration"
        ar = re.search(r'<section lang="ar" dir="rtl">(.*?)</section>', html, re.S)
        if not ar or not re.search(r"[؀-ۿ]", ar.group(1)):
            return "failed", "Arabic section contains no Arabic script"
    return "passed", "Arabic marked rtl, English ltr, UTF-8 declared"


def _tests_passed(c: _Ctx) -> Result:
    reps = c.artifacts_of_type("test.report")
    if not reps:
        return "not_run", "no test report"
    for r in reps:
        d = c.store.load(r)
        if not d["passed"]:
            return "failed", f"tests failed: ran {d['ran']}, failures {d['failures']}"
    return "passed", "all test reports passed"


def _approval_before_modification(c: _Ctx) -> Result:
    """Uses the signed checkpoint (not the editable trace): each gated step must have recorded,
    at the moment it started, that all of its approval tokens were granted."""
    gated = [n for n in c.wf.nodes if n.requires_approval]
    if not gated:
        return "not_run", "no approval-gated steps"
    ran = 0
    for n in gated:
        st = c.states.get(n.id)
        if st is None or st.status not in ("completed", "provided", "failed"):
            continue
        ran += 1
        granted: set[str] = set()
        for e in st.events:
            if "approved_with" in e:
                granted |= set(e["approved_with"])
        missing = sorted(set(n.requires_approval) - granted)
        if missing:
            return "failed", f"{n.id} started without approval {missing}"
    if not ran:
        return "not_run", "no gated step has run"
    return "passed", f"{ran} gated steps started only with their approvals granted"


def _pdf_valid(c: _Ctx) -> Result:
    refs = c.artifacts_of_type("application.pdf")
    if not refs:
        return "not_run", "no PDF artifact"
    for r in refs:
        data = Path(r.path).read_bytes()
        if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-32:]:
            return "failed", f"{r.id} is not a well-formed PDF"
    return "passed", f"{len(refs)} PDF(s) well-formed"


def _slides_nonempty(c: _Ctx) -> Result:
    refs = c.artifacts_of_type("presentation.slides")
    if not refs:
        return "not_run", "no slides"
    for r in refs:
        n = c.store.load(r).count("\n---")
        if n < 2:
            return "failed", f"{r.id} has fewer than 2 slides"
    return "passed", "slides present"


CHECKS: dict[str, Callable[[_Ctx], Result]] = {
    "outputs_exist": _outputs_exist,
    "schemas_valid": _schemas_valid,
    "provenance_consistent": _provenance_consistent,
    "citations_preserved": _citations_preserved,
    "values_preserved": _values_preserved,
    "unicode_nfc": _unicode_nfc,
    "rtl_markup": _rtl_markup,
    "tests_passed": _tests_passed,
    "approval_before_modification": _approval_before_modification,
    "pdf_valid": _pdf_valid,
    "slides_nonempty": _slides_nonempty,
}


def validate_run(wf: Workflow, states: dict[str, Any], outputs: dict[str, ArtifactRef], store: ArtifactStore,
                 types: TypeRegistry, trace: Path) -> dict[str, Any]:
    c = _Ctx(wf, states, outputs, store, types, trace)
    results = []
    for name in wf.acceptance:
        fn = CHECKS.get(name)
        if fn is None:
            results.append({"check": name, "status": "not_run", "detail": "unknown check"})
            continue
        try:
            status, detail = fn(c)
        except Exception as exc:
            status, detail = "failed", f"check raised {exc!r}"
        results.append({"check": name, "status": status, "detail": detail})
    passed = all(r["status"] != "failed" for r in results) and any(r["status"] == "passed" for r in results)
    return {"passed": passed, "checks": results,
            "counts": {s: sum(1 for r in results if r["status"] == s) for s in ("passed", "failed", "not_run")}}
