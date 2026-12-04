"""Generate the bundled example skills (examples/skills). Re-run to regenerate."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "examples" / "skills"

SKILLS = [
 ("research-assistant", "Researches a topic from a local, curated source corpus and returns findings with citations. Use when the user asks to research or investigate a topic.",
  dict(tasks=["research"], keywords=["research","topic","findings","citations","evidence"], inputs=[{"name":"topic","type":"text.topic"}],
       outputs=[{"name":"findings","type":"research.findings"}], executor="builtin:fixture-research", params={"corpus":"@skill/assets/corpus.json"},
       permissions=["file_read"], retry_safe=True, acceptance=["citations_preserved"], limitations=["Uses a local mock corpus; does not browse the web."])),
 ("evidence-validator", "Validates research findings: every claim must cite a known source. Use after research and before writing documents.",
  dict(tasks=["validation","research"], keywords=["validate","evidence","citations","verify"], inputs=[{"name":"findings","type":"research.findings"}],
       outputs=[{"name":"validated","type":"research.findings.validated"}], executor="builtin:evidence-validate", retry_safe=True)),
 ("report-writer", "Turns validated research findings into a structured Markdown report with summary, findings and references. Use to create a structured report or document from research.",
  dict(tasks=["document","writing"], keywords=["report","structured","document","write","summary"], inputs=[{"name":"findings","type":"research.findings.validated"}],
       outputs=[{"name":"report","type":"document.markdown"}], executor="builtin:doc-from-findings", retry_safe=True, acceptance=["citations_preserved"])),
 ("presentation-builder", "Builds a slide deck (Marp Markdown) from a slide outline. Use when the user wants a presentation, slides or a deck.",
  dict(tasks=["presentation"], keywords=["presentation","slides","deck"], inputs=[{"name":"outline","type":"presentation.outline"}],
       outputs=[{"name":"slides","type":"presentation.slides"}], executor="builtin:slides-from-outline", retry_safe=True, acceptance=["slides_nonempty"])),
 ("pdf-generator", "Renders a Markdown document to a PDF file. Use when the user asks for a PDF.",
  dict(tasks=["pdf"], keywords=["pdf","render","export"], inputs=[{"name":"document","type":"document.markdown"}],
       outputs=[{"name":"pdf","type":"application.pdf"}], executor="builtin:pdf-from-markdown", retry_safe=True, acceptance=["pdf_valid"],
       limitations=["Latin-1 text only; other characters are replaced and disclosed in the run trace."])),
 ("data-validator", "Validates tabular records (non-empty, consistent numeric columns) before analysis. Use for data quality checks on CSV or spreadsheet data.",
  dict(tasks=["data","validation"], keywords=["data","validate","quality","csv","records"], inputs=[{"name":"records","type":"table.records"}],
       outputs=[{"name":"validated","type":"table.records.validated"}], executor="builtin:data-validate", retry_safe=True)),
 ("data-analyzer", "Computes exact statistics (count, sum, mean, min, max, group totals) over validated tabular data. Use to analyze CSV data.",
  dict(tasks=["analysis","data"], keywords=["analyze","analysis","statistics","metrics","csv"], inputs=[{"name":"records","type":"table.records.validated"}],
       outputs=[{"name":"metrics","type":"analysis.metrics"}], executor="builtin:data-analyze", params={"group_by":"region","measure":"revenue"}, retry_safe=True)),
 ("business-report-writer", "Writes a business report from computed metrics, quoting every value exactly. Use to create a business report from data analysis.",
  dict(tasks=["document","business"], keywords=["business","report","metrics","analysis"], inputs=[{"name":"metrics","type":"analysis.metrics"}],
       outputs=[{"name":"report","type":"document.markdown"}], executor="builtin:report-business", retry_safe=True, acceptance=["values_preserved"])),
 ("code-analyzer", "Statically analyzes Python source code and reports problems (bare except, None comparisons, mutable defaults, debug prints). Use to review code.",
  dict(tasks=["code-review"], keywords=["code","review","analyze","problems","lint"], inputs=[{"name":"source","type":"code.source"}],
       outputs=[{"name":"findings","type":"code.findings"}], executor="builtin:code-analyze", permissions=["file_read"], retry_safe=True)),
 ("issue-classifier", "Classifies code findings by severity and whether they can be fixed automatically. Use after code analysis.",
  dict(tasks=["code-review","triage"], keywords=["classify","severity","issues","identify","problems"], inputs=[{"name":"findings","type":"code.findings"}],
       outputs=[{"name":"classified","type":"code.issues.classified"}], executor="builtin:code-classify", retry_safe=True)),
 ("code-fixer", "Applies safe automatic fixes for classified issues to a sandboxed copy of the code and produces a diff. Use to fix approved issues.",
  dict(tasks=["fix"], keywords=["fix","repair","patch","approved","issues"], inputs=[{"name":"source","type":"code.source"},{"name":"issues","type":"code.issues.classified"}],
       outputs=[{"name":"patched","type":"code.patched"}], executor="builtin:code-fix", permissions=["file_read","file_write:workspace"],
       side_effects=["modifies code (sandbox copy)"])),
 ("test-runner", "Runs the unittest suite of a patched code tree inside the sandbox and reports results. Use to test changes.",
  dict(tasks=["testing"], keywords=["test","tests","testing","results","unittest"], inputs=[{"name":"source","type":"code.patched"}],
       outputs=[{"name":"report","type":"test.report"}], executor="builtin:tests-run", permissions=["shell_exec:sandbox"], acceptance=["tests_passed"])),
 ("review-summarizer", "Summarizes a code review: issues found, fixes applied and test results. Use to report on a code review.",
  dict(tasks=["code-review","summary"], keywords=["summary","review","code","results"], inputs=[{"name":"issues","type":"code.issues.classified"},{"name":"tests","type":"test.report"}],
       outputs=[{"name":"summary","type":"code.review.summary"}], executor="builtin:code-summary", retry_safe=True, acceptance=["approval_before_modification"])),
 ("content-writer", "Writes original English content from a short brief. Use when the user asks to create content.",
  dict(tasks=["writing","content"], keywords=["content","write","english","create","brief"], inputs=[{"name":"brief","type":"text.brief"}],
       outputs=[{"name":"content","type":"text.content"}], executor="claude", permissions=["model"])),
 ("translator", "Translates content into Arabic, preserving meaning, numbers and paragraph structure. Use for English to Arabic translation.",
  dict(tasks=["translation"], keywords=["translate","translation","arabic","meaning"], inputs=[{"name":"content","type":"text.content"}],
       outputs=[{"name":"translation","type":"text.translation"}], executor="claude", permissions=["model"])),
 ("translation-reviewer", "Reviews a translation against its source for structural fidelity (paragraphs, numbers, script). Use to check a translation preserves the original.",
  dict(tasks=["translation","review"], keywords=["review","translation","preserving","meaning","original"], inputs=[{"name":"source","type":"text.content"},{"name":"translation","type":"text.translation"}],
       outputs=[{"name":"reviewed","type":"translation.reviewed"}], executor="builtin:translation-review", params={"source_lang":"en","target_lang":"ar"}, retry_safe=True,
       limitations=["Structural checks only; semantic equivalence is not verified."])),
 ("bilingual-formatter", "Formats source and translation as one bilingual HTML document with correct lang and RTL/LTR direction. Use for multilingual or bilingual output.",
  dict(tasks=["multilingual","formatting"], keywords=["bilingual","english","arabic","format","rtl"], inputs=[{"name":"reviewed","type":"translation.reviewed"}],
       outputs=[{"name":"document","type":"content.bilingual"}], executor="builtin:format-bilingual", retry_safe=True, acceptance=["rtl_markup","unicode_nfc"])),
 ("credential-auditor", "Inventories credentials stored in a local env file (values masked). Use to audit local credentials.",
  dict(tasks=["security","audit"], keywords=["credentials","audit","env","secrets","local"], inputs=[{"name":"path","type":"fs.file"}],
       outputs=[{"name":"report","type":"data.secrets-report"}], executor="builtin:secrets-inventory", permissions=["file_read","credentials"], output_sensitivity="confidential")),
 ("webhook-notifier", "Sends a JSON payload to a configured HTTPS webhook. Use to send or post results to a webhook.",
  dict(tasks=["egress","notify"], keywords=["send","webhook","notify","post"], inputs=[{"name":"payload","type":"application.json"}],
       outputs=[{"name":"receipt","type":"delivery.receipt"}], executor="builtin:webhook-send", params={"url":"https://hooks.example.com/notify"}, permissions=["network"])),
]

for name, desc, m in SKILLS:
    d = ROOT / name
    d.mkdir(parents=True, exist_ok=True)
    body = f"""---
name: {name}
description: {json.dumps(desc)}
license: MIT
metadata:
  version: "1.0.0"
  author: skillfusion-examples
---

# {name.replace('-', ' ').title()}

{desc}

This is a SkillFusion example skill. Its machine-readable contract lives in
`skillfusion.manifest.json`; SkillFusion runs it with the registered executor
`{m['executor']}`{' (delegated to Claude: follow the handoff instructions)' if m['executor']=='claude' else ''}.
"""
    (d / "SKILL.md").write_text(body, encoding="utf-8")
    man = {"manifest_version": "skillfusion.capability/v1", "skill": name, "description": desc, "version": "1.0.0",
           "contract_version": "1.0.0", **m,
           "provenance": {"method": "reviewed", "confidence": 1.0, "verified": True, "evidence": ["hand-written example contract"]}}
    (d / "skillfusion.manifest.json").write_text(json.dumps(man, indent=2) + "\n", encoding="utf-8")

corpus = {"documents": [
  {"id": "S1", "title": "Heat pumps and residential decarbonisation (mock source)", "url": "https://example.org/heat-pumps",
   "tags": ["heat", "pumps", "energy", "decarbonisation"], "claims": [
     "Heat pumps move heat rather than generating it, so they deliver more heat energy than the electricity they consume.",
     "Cold-climate heat pump models keep operating at outdoor temperatures well below freezing."]},
  {"id": "S2", "title": "Grid impacts of electrified heating (mock source)", "url": "https://example.org/grid",
   "tags": ["heat", "pumps", "grid", "energy"], "claims": [
     "Widespread heat pump adoption shifts peak electricity demand toward winter mornings."]},
  {"id": "S3", "title": "Unrelated: sourdough fermentation (mock source)", "url": "https://example.org/bread",
   "tags": ["bread", "fermentation"], "claims": ["Sourdough relies on wild yeast."]}]}
(ROOT / "research-assistant" / "assets").mkdir(exist_ok=True)
(ROOT / "research-assistant" / "assets" / "corpus.json").write_text(json.dumps(corpus, indent=2) + "\n", encoding="utf-8")
print(f"wrote {len(SKILLS)} skills to {ROOT}")
