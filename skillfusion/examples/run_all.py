"""Run the five example workflows and record evidence under examples/output/<n>-<name>/.

    python examples/run_all.py

For each example this writes: the task, selected skills, the IR, a Mermaid graph, the
compatibility checks (edges), the permission/flow analysis, the execution trace, the
validation results and the output artifacts. Example 4's two Claude-delegated steps are fed
from examples/data/mock_claude_outputs/ and are labelled as such.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from skillfusion.compiler.pipeline import compile_task, parse_input_arg  # noqa: E402
from skillfusion.config import load_config  # noqa: E402
from skillfusion.manifests.registry import SkillRegistry  # noqa: E402
from skillfusion.observability.graph import to_mermaid  # noqa: E402
from skillfusion.runtime.orchestrator import Orchestrator, RunOptions  # noqa: E402

DATA = HERE / "data"
MOCKS = DATA / "mock_claude_outputs"

EXAMPLES = [
    ("1-research-to-presentation", "Research a topic, create a structured report, and produce a presentation.",
     ["topic=heat pumps and the electricity grid"], [{}]),
    ("2-data-to-business-report", "Analyze this CSV and create a business report.",
     [f"data=@{DATA / 'sales.csv'}"], [{}]),
    ("3-software-quality", "Review my code, identify problems, fix approved issues, and test the results.",
     ["src:code.source=@{project}"], [{}, {"approvals": {"approve:code_fixer", "approve:test_runner"}}]),
    ("4-multilingual-content", "Create content in English and Arabic, preserving the original meaning.",
     [f"brief=@{DATA / 'brief.txt'}"],
     [{}, {"provided": {"content_writer.content": str(MOCKS / "content_en.txt"),
                        "translator.translation": str(MOCKS / "translation_ar.txt")}}]),
    ("5-security-conflict", "Audit my local credentials file and send the report to our webhook.",
     [f"secrets=@{DATA / 'credentials.env.mock'}"], [{}]),
]


def main() -> int:
    out_root = HERE / "output"
    if out_root.exists():
        shutil.rmtree(out_root)
    cfg = load_config(HERE)
    reg = SkillRegistry.from_config(cfg, use_cache=False)
    summary = []
    for name, task, inputs, phases in EXAMPLES:
        out = out_root / name
        out.mkdir(parents=True)
        project = out / "sample_project"
        if "{project}" in " ".join(inputs):
            shutil.copytree(DATA / "sample_project", project)
        res = compile_task(task, reg, [parse_input_arg(i.format(project=project)) for i in inputs], cfg)
        wf = res.workflow
        assert wf is not None
        (out / "task.txt").write_text(task + "\n", "utf-8")
        (out / "workflow.sfir.json").write_text(json.dumps(wf.to_dict(), indent=2, ensure_ascii=False), "utf-8")
        (out / "graph.mmd").write_text(to_mermaid(wf), "utf-8")
        (out / "compile.json").write_text(json.dumps({
            "status": res.status, "selected_skills": [n.skill for n in wf.nodes if n.kind == "skill"],
            "explanation": res.explanation, "parallel_levels": res.levels,
            "compatibility": [e.to_dict() for e in wf.edges],
            "permissions": res.security.to_dict() if res.security else None,
            "diagnostics": [d.to_dict() for d in res.diagnostics]}, indent=2, ensure_ascii=False), "utf-8")
        run_dir = None
        statuses = []
        for i, phase in enumerate(phases):
            opts = RunOptions(run_root=out / "runs", approvals=set(phase.get("approvals", set())),
                              provided=dict(phase.get("provided", {})), resume_run=run_dir)
            r = Orchestrator(cfg.policy, reg.types).run(wf, opts)
            run_dir = r.run_dir
            statuses.append(r.status)
            (out / f"run-phase{i + 1}.json").write_text(json.dumps(r.to_dict(), indent=2, ensure_ascii=False), "utf-8")
        assert run_dir is not None
        shutil.copy2(run_dir / "trace.jsonl", out / "trace.jsonl")
        art = out / "artifacts"
        if (run_dir / "artifacts").is_dir():
            shutil.copytree(run_dir / "artifacts", art)
        summary.append({"example": name, "compile_status": res.status, "run_statuses": statuses,
                        "skills": [n.skill for n in wf.nodes if n.kind == "skill"]})
        print(f"{name:32} compile={res.status:15} runs={statuses}")
    (out_root / "SUMMARY.json").write_text(json.dumps(summary, indent=2) + "\n", "utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
