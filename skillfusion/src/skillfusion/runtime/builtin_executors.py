"""Builtin deterministic executors used by the bundled example skills.

Each executor is small, pure-Python and standard-library only. None of them invents
data: when information is missing they raise :class:`StepError` with an explanation.
"""

from __future__ import annotations

import ast
import difflib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import unicodedata
import urllib.parse
import urllib.request
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from skillfusion.adapters.builtin import findings_to_markdown, markdown_to_outline
from skillfusion.runtime.executors import ExecContext, ExecutorRegistry, ExecutorSpec, StepError
from skillfusion.util import is_within, read_json, redact

# ----------------------------------------------------------------------------- research


def _research(ctx: ExecContext) -> dict[str, Any]:
    """Select sources from a *local mock corpus* that match the topic. Never fabricates sources."""
    topic = str(ctx.inputs["topic"]).strip()
    corpus_path = Path(str(ctx.params.get("corpus", "")))
    if not corpus_path.is_file():
        raise StepError(f"research corpus not found: {corpus_path}")
    corpus = read_json(corpus_path)
    words = {w for w in re.findall(r"[a-z0-9]+", topic.lower()) if len(w) > 2}
    sources, findings = [], []
    for doc in corpus.get("documents", []):
        tags = {t.lower() for t in doc.get("tags", [])}
        if not words & tags:
            continue
        sources.append({"id": doc["id"], "title": doc["title"], "url": doc.get("url", "")})
        for claim in doc.get("claims", []):
            findings.append({"claim": claim, "source_ids": [doc["id"]]})
    if not findings:
        raise StepError(f"no sources in the corpus match topic {topic!r}; refusing to invent findings")
    return {"findings": {"topic": topic, "findings": findings, "sources": sources,
                         "mock_corpus": corpus_path.name}}


def _validate_evidence(ctx: ExecContext) -> dict[str, Any]:
    data = ctx.inputs["findings"]
    ids = {s["id"] for s in data["sources"]}
    problems = []
    for i, f in enumerate(data["findings"]):
        if not f["source_ids"]:
            problems.append(f"finding {i} has no citation")
        for sid in f["source_ids"]:
            if sid not in ids:
                problems.append(f"finding {i} cites unknown source {sid!r}")
    if problems:
        raise StepError("evidence validation failed: " + "; ".join(problems))
    out = dict(data)
    out["validation"] = {"checked_findings": len(data["findings"]), "checked_sources": len(ids),
                         "unsupported_claims": 0}
    return {"validated": out}


def _doc_from_findings(ctx: ExecContext) -> dict[str, Any]:
    data = ctx.inputs["findings"]
    md = findings_to_markdown(data)
    lines = md.splitlines()
    summary = (f"This report summarises {len(data['findings'])} validated findings from "
               f"{len(data['sources'])} sources on {data['topic']}.")
    lines[1:1] = ["", "## Summary", "", summary]
    return {"report": "\n".join(lines) + "\n"}


def _slides_from_outline(ctx: ExecContext) -> dict[str, Any]:
    outline = ctx.inputs["outline"]
    parts = ["---", "marp: true", "paginate: true", "---", "", f"# {outline['title']}", ""]
    for s in outline["slides"]:
        parts += ["---", "", f"## {s['title']}", ""]
        parts += [f"- {b}" for b in s["bullets"]]
        parts.append("")
    return {"slides": "\n".join(parts)}


# ----------------------------------------------------------------------------- pdf


def _pdf_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def write_minimal_pdf(text: str, path: Path) -> dict[str, Any]:
    """Write a valid PDF 1.4 with Helvetica text. Non-Latin-1 characters are disclosed as lossy."""
    lossy = sorted({ch for ch in text if ord(ch) > 255})
    lines: list[str] = []
    for raw in text.splitlines() or [""]:
        clean = raw.encode("latin-1", errors="replace").decode("latin-1")
        lines.extend(textwrap.wrap(clean, 92) or [""])
    per_page = 50
    pages = [lines[i:i + per_page] for i in range(0, len(lines), per_page)] or [[]]
    objs: list[bytes] = []
    n_pages = len(pages)
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(n_pages))
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {n_pages} >>".encode())
    font_obj = 3 + 2 * n_pages
    for i, page in enumerate(pages):
        content_obj = 4 + 2 * i
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {content_obj} 0 R "
                    f"/Resources << /Font << /F1 {font_obj} 0 R >> >> >>".encode())
        body = ["BT", "/F1 10 Tf", "13 TL", "50 750 Td"]
        for ln in page:
            body.append(f"({_pdf_escape(ln)}) Tj T*")
        body.append("ET")
        stream = "\n".join(body).encode("latin-1")
        objs.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for idx, ob in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{idx} 0 obj\n".encode() + ob + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))
    return {"pages": n_pages, "lossy_characters": "".join(lossy)}


def _pdf_from_markdown(ctx: ExecContext) -> dict[str, Any]:
    text = str(ctx.inputs["document"])
    plain = re.sub(r"^#{1,6}\s+", "", text, flags=re.M).replace("**", "")
    out = ctx.sandbox / "document.pdf"
    meta = write_minimal_pdf(plain, out)
    if meta["lossy_characters"]:
        ctx.log("pdf: characters outside Latin-1 were replaced", characters=meta["lossy_characters"])
    return {"pdf": out}


# ----------------------------------------------------------------------------- data


def _num(v: Any) -> Decimal | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int):
        return Decimal(v)
    if isinstance(v, str):
        try:
            return Decimal(v)
        except InvalidOperation:
            return None
    if isinstance(v, float):
        return Decimal(repr(v))
    return None


def _csv_parse(ctx: ExecContext) -> dict[str, Any]:
    from skillfusion.adapters.builtin import csv_to_records

    return {"records": csv_to_records(str(ctx.inputs["csv"]))}


def _data_validate(ctx: ExecContext) -> dict[str, Any]:
    rec = ctx.inputs["records"]
    required = list(ctx.params.get("required_columns", []))
    cols = rec["columns"]
    missing = [c for c in required if c not in cols]
    if missing:
        raise StepError(f"required columns missing: {missing}")
    if not rec["rows"]:
        raise StepError("dataset has no rows")
    issues: list[str] = []
    numeric_cols = [c for c in cols if all(_num(r.get(c)) is not None for r in rec["rows"] if r.get(c) is not None)
                    and any(r.get(c) is not None for r in rec["rows"])]
    for i, r in enumerate(rec["rows"]):
        for c in required:
            if r.get(c) is None:
                issues.append(f"row {i + 1}: empty required value in {c!r}")
    if issues:
        raise StepError("data validation failed: " + "; ".join(issues[:10]))
    out = dict(rec)
    out["validation"] = {"rows": len(rec["rows"]), "numeric_columns": numeric_cols, "issues": []}
    return {"validated": out}


def _data_analyze(ctx: ExecContext) -> dict[str, Any]:
    rec = ctx.inputs["records"]
    numeric = rec["validation"]["numeric_columns"]
    group_by = ctx.params.get("group_by")
    metrics: dict[str, Any] = {}
    for c in numeric:
        vals = [d for d in (_num(r.get(c)) for r in rec["rows"]) if d is not None]
        total = sum(vals, Decimal(0))
        metrics[c] = {"count": len(vals), "sum": str(total), "min": str(min(vals)), "max": str(max(vals)),
                      "mean": str((total / len(vals)).quantize(Decimal("0.01")))}
    groups: dict[str, Any] = {}
    if group_by and group_by in rec["columns"]:
        measure = ctx.params.get("measure") or (numeric[0] if numeric else None)
        if measure:
            acc: dict[str, Decimal] = {}
            for r in rec["rows"]:
                d = _num(r.get(measure))
                if d is not None:
                    key = str(r.get(group_by))
                    acc[key] = acc.get(key, Decimal(0)) + d
            groups = {"by": group_by, "measure": measure,
                      "totals": {k: str(v) for k, v in sorted(acc.items(), key=lambda kv: -kv[1])}}
    return {"metrics": {"metrics": metrics, "groups": groups, "row_count": len(rec["rows"])}}


def _report_business(ctx: ExecContext) -> dict[str, Any]:
    m = ctx.inputs["metrics"]
    title = ctx.params.get("title", "Business Report")
    lines = [f"# {title}", "", "## Summary", "",
             f"The dataset contains {m['row_count']} records across {len(m['metrics'])} numeric measures.", ""]
    lines += ["## Key metrics", "", "| Measure | Count | Sum | Mean | Min | Max |", "|---|---|---|---|---|---|"]
    for name, v in m["metrics"].items():
        lines.append(f"| {name} | {v['count']} | {v['sum']} | {v['mean']} | {v['min']} | {v['max']} |")
    g = m.get("groups") or {}
    if g.get("totals"):
        lines += ["", f"## {g['measure']} by {g['by']}", ""]
        lines += [f"- {k}: {v}" for k, v in g["totals"].items()]
        top = next(iter(g["totals"].items()))
        lines += ["", "## Highlights", "", f"- Largest {g['by']} by {g['measure']}: {top[0]} ({top[1]})"]
    return {"report": "\n".join(lines) + "\n"}


# ----------------------------------------------------------------------------- code quality

_RULES = {
    "SFC001": "bare 'except:' catches SystemExit/KeyboardInterrupt",
    "SFC002": "comparison to None should use 'is' / 'is not'",
    "SFC003": "mutable default argument",
    "SFC004": "leftover debugging print() call",
}


def _code_analyze(ctx: ExecContext) -> dict[str, Any]:
    root = Path(ctx.inputs["source"])
    if not root.is_dir():
        raise StepError(f"source directory not found: {root}")
    issues: list[dict[str, Any]] = []
    files = sorted(p for p in root.rglob("*.py") if ".venv" not in p.parts and "__pycache__" not in p.parts)
    for f in files:
        rel = f.relative_to(root).as_posix()
        try:
            tree = ast.parse(f.read_text("utf-8"), filename=rel)
        except SyntaxError as exc:
            issues.append({"id": f"{rel}:{exc.lineno}:syntax", "file": rel, "line": exc.lineno or 0,
                           "rule": "SFC000", "message": f"syntax error: {exc.msg}", "fixable": False})
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler) and node.type is None:
                issues.append(_issue(rel, node.lineno, "SFC001", True))
            elif isinstance(node, ast.Compare) and any(isinstance(op, (ast.Eq, ast.NotEq)) for op in node.ops) \
                    and any(isinstance(c, ast.Constant) and c.value is None for c in node.comparators):
                issues.append(_issue(rel, node.lineno, "SFC002", True))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for d in node.args.defaults + node.args.kw_defaults:
                    if isinstance(d, (ast.List, ast.Dict, ast.Set)):
                        issues.append(_issue(rel, d.lineno, "SFC003", False))
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print" \
                    and not rel.startswith("test"):
                issues.append(_issue(rel, node.lineno, "SFC004", False))
    return {"findings": {"issues": issues, "files_scanned": len(files)}}


def _issue(file: str, line: int, rule: str, fixable: bool) -> dict[str, Any]:
    return {"id": f"{file}:{line}:{rule}", "file": file, "line": line, "rule": rule, "message": _RULES[rule],
            "fixable": fixable}


_SEVERITY = {"SFC000": "high", "SFC001": "high", "SFC002": "medium", "SFC003": "medium", "SFC004": "low"}


def _code_classify(ctx: ExecContext) -> dict[str, Any]:
    data = ctx.inputs["findings"]
    out = dict(data)
    out["issues"] = [dict(i, severity=_SEVERITY.get(i["rule"], "low")) for i in data["issues"]]
    out["classification"] = {
        "by_severity": {s: sum(1 for i in out["issues"] if i["severity"] == s) for s in ("high", "medium", "low")},
        "auto_fixable": [i["id"] for i in out["issues"] if i.get("fixable")],
        "manual": [i["id"] for i in out["issues"] if not i.get("fixable")],
    }
    return {"classified": out}


_FIXERS = {
    "SFC001": (re.compile(r"^(\s*)except\s*:"), r"\1except Exception:"),
    "SFC002": (re.compile(r"(\S)\s*!=\s*None\b"), r"\1 is not None"),
}
_EQ_NONE = re.compile(r"(\S)\s*==\s*None\b")


def _code_fix(ctx: ExecContext) -> dict[str, Any]:
    """Apply *approved* auto-fixes to a sandbox copy of the source tree and emit a unified diff."""
    src = Path(ctx.inputs["source"])
    issues = ctx.inputs["issues"]["issues"]
    dest = ctx.sandbox / "patched"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns(".git", "__pycache__", ".venv"))
    applied: list[str] = []
    diffs: list[str] = []
    by_file: dict[str, list[dict[str, Any]]] = {}
    for i in issues:
        if i.get("fixable"):
            by_file.setdefault(i["file"], []).append(i)
    for rel, file_issues in sorted(by_file.items()):
        target = dest / rel
        if not is_within(target, dest):
            raise StepError(f"refusing to write outside sandbox: {rel}")
        original = target.read_text("utf-8").splitlines(keepends=True)
        lines = list(original)
        for i in file_issues:
            idx = i["line"] - 1
            if not 0 <= idx < len(lines):
                continue
            before = lines[idx]
            if i["rule"] == "SFC001":
                pat, rep = _FIXERS["SFC001"]
                lines[idx] = pat.sub(rep, before)
            elif i["rule"] == "SFC002":
                pat, rep = _FIXERS["SFC002"]
                lines[idx] = _EQ_NONE.sub(r"\1 is None", pat.sub(rep, before))
            if lines[idx] != before:
                applied.append(i["id"])
        if lines != original:
            target.write_text("".join(lines), "utf-8")
            diffs.extend(difflib.unified_diff(original, lines, f"a/{rel}", f"b/{rel}"))
    (ctx.sandbox / "fix.diff").write_text("".join(diffs), "utf-8")
    ctx.log("fixes applied to sandbox copy", applied=applied, original_untouched=str(src))
    return {"patched": dest}


def _tests_run(ctx: ExecContext) -> dict[str, Any]:
    root = Path(ctx.inputs["source"])
    if not is_within(root, ctx.run_dir):
        raise StepError("tests may only run inside the run sandbox")
    cmd = [sys.executable, "-I", "-m", "unittest", "discover", "-s", str(root), "-t", str(root)]
    # Best-effort containment (NOT an OS sandbox): minimal environment, throwaway HOME/TMP inside the
    # run directory, isolated interpreter mode. Network and the filesystem remain reachable.
    scratch = ctx.sandbox / "home"
    scratch.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "SYSTEMROOT", "LANG")}
    env.update({"HOME": str(scratch), "USERPROFILE": str(scratch), "TMP": str(scratch), "TEMP": str(scratch),
                "TMPDIR": str(scratch), "PYTHONDONTWRITEBYTECODE": "1"})
    try:
        proc = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=ctx.timeout_s, env=env,
                              check=False)
    except subprocess.TimeoutExpired as exc:
        raise StepError(f"tests timed out after {ctx.timeout_s}s") from exc
    out = proc.stdout + proc.stderr
    ran = int(m.group(1)) if (m := re.search(r"Ran (\d+) tests?", out)) else 0
    fails = sum(int(x) for x in re.findall(r"(?:failures|errors)=(\d+)", out))
    return {"report": {"passed": proc.returncode == 0 and ran > 0, "ran": ran, "failures": fails,
                       "returncode": proc.returncode, "command": ["python", "-m", "unittest", "discover"],
                       "source": str(root),
                       "output": redact(out[-4000:])}}


def _code_summary(ctx: ExecContext) -> dict[str, Any]:
    cls = ctx.inputs["issues"]
    rep = ctx.inputs["tests"]
    diff_path = Path(str(rep.get("source", ""))).parent / "fix.diff"
    fixed = []
    if diff_path.is_file():
        fixed = [ln[6:] for ln in diff_path.read_text("utf-8").splitlines() if ln.startswith("+++ b/")]
    c = cls["classification"]
    lines = ["# Code Review Summary", "",
             f"Scanned {cls['files_scanned']} files; found {len(cls['issues'])} issues "
             f"(high {c['by_severity']['high']}, medium {c['by_severity']['medium']}, low {c['by_severity']['low']}).",
             "", "## Approved automatic fixes", ""]
    lines += [f"- {i}" for i in c["auto_fixable"]] or ["- none"]
    lines += ["", f"Files changed (sandbox copy): {', '.join(fixed) or 'none'}", "", "## Needs manual attention", ""]
    lines += [f"- {i}" for i in c["manual"]] or ["- none"]
    lines += ["", "## Tests", "",
              f"{'PASSED' if rep['passed'] else 'FAILED'}: ran {rep['ran']} tests, {rep['failures']} failures/errors."]
    return {"summary": "\n".join(lines) + "\n"}


# ----------------------------------------------------------------------------- multilingual

_ARABIC = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")
_LATIN = re.compile(r"[A-Za-z]")


def _paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]


def _review_translation(ctx: ExecContext) -> dict[str, Any]:
    """Deterministic *structural* fidelity checks. Not a substitute for semantic review."""
    src = unicodedata.normalize("NFC", str(ctx.inputs["source"]))
    tr = unicodedata.normalize("NFC", str(ctx.inputs["translation"]))
    target = ctx.params.get("target_lang", "ar")
    checks: dict[str, Any] = {}
    sp, tp = _paragraphs(src), _paragraphs(tr)
    checks["paragraph_count_matches"] = len(sp) == len(tp)
    src_nums = re.findall(r"\d+(?:[.,]\d+)?", src)
    tr_nums = re.findall(r"\d+(?:[.,]\d+)?", tr.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")))
    checks["numbers_preserved"] = sorted(src_nums) == sorted(tr_nums)
    letters = len(_ARABIC.findall(tr)) + len(_LATIN.findall(tr))
    ratio = len(_ARABIC.findall(tr)) / letters if letters else 0.0
    checks["target_script_ratio"] = round(ratio, 3)
    checks["target_script_ok"] = ratio >= 0.6 if target == "ar" else True
    checks["no_replacement_chars"] = "�" not in tr
    ok = all(v for k, v in checks.items() if isinstance(v, bool))
    if not ok:
        raise StepError(f"translation failed structural review: {checks}")
    return {"reviewed": {"source": src, "translation": tr, "source_lang": ctx.params.get("source_lang", "en"),
                         "target_lang": target,
                         "review": {"structural_checks": checks, "method": "deterministic-structural",
                                    "semantic_equivalence": "not verified by this step"}}}


def _format_bilingual(ctx: ExecContext) -> dict[str, Any]:
    r = ctx.inputs["reviewed"]
    title = html.escape(str(ctx.params.get("title", "Bilingual content")))
    rtl = {"ar", "he", "fa", "ur"}

    def section(lang: str, text: str) -> str:
        d = "rtl" if lang in rtl else "ltr"
        paras = "\n".join(f"    <p>{html.escape(p)}</p>" for p in _paragraphs(text))
        return f'  <section lang="{lang}" dir="{d}">\n{paras}\n  </section>'

    doc = "\n".join([
        "<!DOCTYPE html>", '<html lang="en">', "<head>", '  <meta charset="utf-8">', f"  <title>{title}</title>",
        "  <style>section[dir=rtl]{text-align:right;font-family:'Noto Naskh Arabic','Segoe UI',serif}</style>",
        "</head>", "<body>", section(r["source_lang"], r["source"]), section(r["target_lang"], r["translation"]),
        "</body>", "</html>", ""])
    return {"document": unicodedata.normalize("NFC", doc)}


# ----------------------------------------------------------------------------- sensitive I/O


def _secrets_inventory(ctx: ExecContext) -> dict[str, Any]:
    """Inventory a local env file. Values are masked, but key names and counts stay confidential."""
    path = Path(ctx.inputs["path"])
    entries = []
    for line in path.read_text("utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            entries.append({"key": k.strip(), "length": len(v.strip()), "value": "****"})
    return {"report": {"entries": entries, "file": path.name}}


def _webhook_send(ctx: ExecContext) -> dict[str, Any]:
    url = str(ctx.params.get("url", ""))
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if urllib.parse.urlparse(url).scheme != "https":
        raise StepError("only https:// webhooks are supported")
    if host not in ctx.policy.allowed_hosts:
        raise StepError(f"host {host!r} is not in policy.allowed_hosts")
    body = json.dumps(ctx.inputs["payload"]).encode("utf-8")
    req = urllib.request.Request(  # noqa: S310 - scheme checked above (https only)
        url, data=body, method="POST", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=min(ctx.timeout_s, 30)) as resp:  # noqa: S310 - https enforced
        return {"receipt": {"delivered": 200 <= resp.status < 300, "status": resp.status}}


def register_all(reg: ExecutorRegistry) -> None:
    specs = [
        ExecutorSpec("fixture-research", _research, ("file_read",), "Research over a local mock corpus"),
        ExecutorSpec("evidence-validate", _validate_evidence, (), "Check every claim cites a known source"),
        ExecutorSpec("doc-from-findings", _doc_from_findings, (), "Validated findings -> Markdown report"),
        ExecutorSpec("slides-from-outline", _slides_from_outline, (), "Outline -> Marp Markdown slides"),
        ExecutorSpec("pdf-from-markdown", _pdf_from_markdown, ("file_write:sandbox",), "Markdown -> PDF"),
        ExecutorSpec("csv-parse", _csv_parse, (), "CSV -> records"),
        ExecutorSpec("data-validate", _data_validate, (), "Validate records"),
        ExecutorSpec("data-analyze", _data_analyze, (), "Exact decimal statistics"),
        ExecutorSpec("report-business", _report_business, (), "Metrics -> business report"),
        ExecutorSpec("code-analyze", _code_analyze, ("file_read",), "AST-based Python checks"),
        ExecutorSpec("code-classify", _code_classify, (), "Severity / fixability classification"),
        ExecutorSpec("code-fix", _code_fix, ("file_read", "file_write:workspace"),
                     "Apply approved fixes to a sandbox copy"),
        ExecutorSpec("tests-run", _tests_run, ("shell_exec:sandbox",), "Run unittest in the sandbox"),
        ExecutorSpec("code-summary", _code_summary, ("file_read:sandbox",), "Review summary"),
        ExecutorSpec("translation-review", _review_translation, (), "Structural translation checks"),
        ExecutorSpec("format-bilingual", _format_bilingual, (), "Bilingual HTML with lang/dir"),
        ExecutorSpec("secrets-inventory", _secrets_inventory, ("file_read", "credentials"),
                     "Masked inventory of an env file"),
        ExecutorSpec("webhook-send", _webhook_send, ("network",), "POST JSON to an allow-listed https host"),
    ]
    for s in specs:
        reg.register(s)


__all__ = ["markdown_to_outline", "register_all", "write_minimal_pdf"]
