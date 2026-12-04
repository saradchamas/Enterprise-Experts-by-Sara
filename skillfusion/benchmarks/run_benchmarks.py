"""Reproducible local benchmarks. Run: ``python benchmarks/run_benchmarks.py``.

Measures (on this machine, with synthetic + example skills):

* discovery latency (cold / warm cache) for N skills
* compilation latency for the five example tasks with N noise skills installed
* peak Python memory during discovery + compile (tracemalloc)
* compatibility-check accuracy on a labelled set of (producer, consumer) type pairs
* unnecessary-skill selection rate vs. a keyword-overlap baseline
* workflow success rate on the supported fixtures

The baseline is deliberately simple and common in prompt-only orchestrators: select every
skill whose description shares a keyword with the task, in discovery order.
Results are written to benchmarks/results.json. Nothing here is extrapolated.
"""

from __future__ import annotations

import json
import platform
import random
import shutil
import statistics
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from skillfusion.adapters.builtin import default_adapters  # noqa: E402
from skillfusion.compiler.pipeline import compile_task, parse_input_arg  # noqa: E402
from skillfusion.config import Config  # noqa: E402
from skillfusion.contracts.types import DEFAULT_TYPES  # noqa: E402
from skillfusion.discovery.scanner import discover  # noqa: E402
from skillfusion.manifests.extractor import keywords_from_text  # noqa: E402
from skillfusion.manifests.registry import SkillRegistry  # noqa: E402
from skillfusion.runtime.orchestrator import Orchestrator, RunOptions  # noqa: E402

DATA = ROOT / "examples" / "data"
TASKS = [
    ("Research a topic, create a structured report, and produce a presentation.", ["topic=heat pumps grid"],
     {"research-assistant", "evidence-validator", "report-writer", "presentation-builder"}),
    ("Analyze this CSV and create a business report.", [f"data=@{DATA / 'sales.csv'}"],
     {"data-validator", "data-analyzer", "business-report-writer"}),
    ("Review my code, identify problems, fix approved issues, and test the results.",
     [f"src:code.source=@{DATA / 'sample_project'}"],
     {"code-analyzer", "issue-classifier", "code-fixer", "test-runner", "review-summarizer"}),
    ("Create content in English and Arabic, preserving the original meaning.", [f"brief=@{DATA / 'brief.txt'}"],
     {"content-writer", "translator", "translation-reviewer", "bilingual-formatter"}),
    ("Audit my local credentials file and send the report to our webhook.",
     [f"secrets=@{DATA / 'credentials.env.mock'}"], {"credential-auditor", "webhook-notifier"}),
]
WORDS = ("alpha beta gamma delta report data code slides summary review analyze create topic research translate "
         "pdf csv content english arabic test fix deploy invoice calendar email budget image audio").split()

# (producer type, consumer type, expected: compatible directly or via a non-lossy/lossy adapter chain)
LABELLED_PAIRS = [
    ("research.findings.validated", "research.findings", True), ("research.findings", "research.findings.validated", False),
    ("text.csv", "table.records", True), ("table.records.validated", "table.records", True),
    ("document.markdown", "presentation.outline", True), ("application.pdf", "document.markdown", False),
    ("code.source", "fs.directory", True), ("fs.directory", "code.source", False), ("code.patched", "code.source", False),
    ("text.topic", "text.plain", True), ("text.plain", "text.topic", False), ("analysis.metrics", "text.markdown", True),
    ("research.findings@2", "research.findings@1", False), ("research.findings@1", "research.findings", True),
    ("data.secrets-report", "application.json", True), ("delivery.receipt", "research.findings", False),
    ("text.translation", "text.content", False), ("presentation.slides", "text.markdown", True),
    ("table.records", "document.markdown", True), ("content.bilingual", "text.plain", True),
]


def make_noise(base: Path, n: int, seed: int = 7) -> None:
    rnd = random.Random(seed)
    for i in range(n):
        d = base / f"noise-skill-{i:04d}"
        d.mkdir(parents=True)
        desc = " ".join(rnd.choice(WORDS) for _ in range(12)).capitalize() + ". Use when needed."
        (d / "SKILL.md").write_text(f"---\nname: noise-skill-{i:04d}\ndescription: \"{desc}\"\n---\n\nBody {i}\n",
                                    encoding="utf-8")


def cfg_for(tmp: Path, dirs: list[Path]) -> Config:
    (tmp / "p").mkdir(exist_ok=True)
    return Config(project_dir=tmp / "p", skill_dirs=dirs, trusted_dirs=[ROOT / "examples" / "skills"],
                  include_default_locations=False, cache_dir=tmp / "state")


def bench_discovery(sizes: list[int]) -> list[dict[str, object]]:
    out = []
    for n in sizes:
        tmp = Path(tempfile.mkdtemp())
        make_noise(tmp / "skills", n)
        cfg = cfg_for(tmp, [tmp / "skills"])
        t = time.perf_counter()
        discover(cfg, use_cache=True)
        cold = (time.perf_counter() - t) * 1000
        warm_runs = []
        for _ in range(3):
            t = time.perf_counter()
            res = discover(cfg, use_cache=True)
            warm_runs.append((time.perf_counter() - t) * 1000)
        out.append({"skills": n, "cold_ms": round(cold, 1), "warm_ms_median": round(statistics.median(warm_runs), 1),
                    "warm_cache_hits": res.cache_hits})
        shutil.rmtree(tmp)
    return out


def baseline_select(reg: SkillRegistry, task: str) -> set[str]:
    kws = set(keywords_from_text(task, 40))
    return {s.name for s in reg.all() if kws & set(keywords_from_text(s.record.description, 60))}


def bench_compile(noise_sizes: list[int]) -> list[dict[str, object]]:
    out = []
    for n in noise_sizes:
        tmp = Path(tempfile.mkdtemp())
        make_noise(tmp / "noise", n)
        cfg = cfg_for(tmp, [ROOT / "examples" / "skills", tmp / "noise"])
        tracemalloc.start()
        reg = SkillRegistry.from_config(cfg, use_cache=False)
        rows = []
        for task, inputs, expected in TASKS:
            times = []
            for _ in range(5):
                t = time.perf_counter()
                res = compile_task(task, reg, [parse_input_arg(i) for i in inputs], cfg)
                times.append((time.perf_counter() - t) * 1000)
            chosen = {nd.skill for nd in res.workflow.nodes if nd.kind == "skill"} if res.workflow else set()
            base = baseline_select(reg, task)
            rows.append({"task": task[:48], "compile_ms_median": round(statistics.median(times), 2),
                         "status": res.status, "selected": len(chosen), "expected": len(expected),
                         "exact_match": chosen == expected,
                         "unnecessary": len(chosen - expected), "missing": len(expected - chosen),
                         "baseline_selected": len(base), "baseline_unnecessary": len(base - expected),
                         "baseline_missing": len(expected - base)})
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        sel = sum(int(r["selected"]) for r in rows)
        bsel = sum(int(r["baseline_selected"]) for r in rows)
        out.append({"noise_skills": n, "registry_size": len(reg.all()), "peak_mem_mb": round(peak / 1e6, 1),
                    "tasks": rows,
                    "unnecessary_rate": round(sum(int(r["unnecessary"]) for r in rows) / max(1, sel), 3),
                    "baseline_unnecessary_rate": round(sum(int(r["baseline_unnecessary"]) for r in rows) / max(1, bsel), 3),
                    "baseline_missing_total": sum(int(r["baseline_missing"]) for r in rows)})
        shutil.rmtree(tmp)
    return out


def bench_compat() -> dict[str, object]:
    reg = default_adapters(DEFAULT_TYPES)
    correct = 0
    wrong = []
    for src, dst, expected in LABELLED_PAIRS:
        got = DEFAULT_TYPES.is_subtype(src, dst) or (
            not DEFAULT_TYPES.version_conflict(src, dst) and reg.chain(src, dst, allow_lossy=True) is not None)
        if got == expected:
            correct += 1
        else:
            wrong.append([src, dst, expected, got])
    return {"pairs": len(LABELLED_PAIRS), "accuracy": round(correct / len(LABELLED_PAIRS), 3), "mismatches": wrong}


def bench_success() -> dict[str, object]:
    tmp = Path(tempfile.mkdtemp())
    proj = tmp / "sample_project"
    shutil.copytree(DATA / "sample_project", proj)
    cfg = cfg_for(tmp, [ROOT / "examples" / "skills"])
    reg = SkillRegistry.from_config(cfg, use_cache=False)
    mocks = DATA / "mock_claude_outputs"
    plans = [
        (TASKS[0][0], TASKS[0][1], {}, set(), "completed"),
        (TASKS[1][0], TASKS[1][1], {}, set(), "completed"),
        (TASKS[2][0], [f"src:code.source=@{proj}"], {}, {"approve:code_fixer", "approve:test_runner"}, "completed"),
        (TASKS[3][0], TASKS[3][1], {"content_writer.content": str(mocks / "content_en.txt"),
                                    "translator.translation": str(mocks / "translation_ar.txt")}, set(), "completed"),
        (TASKS[4][0], TASKS[4][1], {}, set(), "blocked"),  # success == correctly blocked
    ]
    results = []
    for task, inputs, provided, approvals, want in plans:
        res = compile_task(task, reg, [parse_input_arg(i) for i in inputs], cfg)
        t = time.perf_counter()
        run = Orchestrator(cfg.policy).run(res.workflow, RunOptions(approvals=approvals, provided=provided,
                                                                    run_root=tmp / "runs"))
        results.append({"task": task[:48], "expected": want, "status": run.status, "ok": run.status == want,
                        "run_ms": round((time.perf_counter() - t) * 1000, 1)})
    shutil.rmtree(tmp)
    return {"workflows": len(results), "success_rate": sum(r["ok"] for r in results) / len(results),
            "runs": results, "note": "Example 4 uses mock outputs for its two Claude-delegated steps."}


def main() -> None:
    res = {"python": sys.version.split()[0], "platform": platform.platform(), "machine": platform.machine(),
           "discovery": bench_discovery([50, 200, 1000]), "compile": bench_compile([0, 200, 1000]),
           "compatibility": bench_compat(), "fixtures": bench_success()}
    (ROOT / "benchmarks" / "results.json").write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
