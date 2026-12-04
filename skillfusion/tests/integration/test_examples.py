"""End-to-end runs of the five example workflows (real deterministic execution on mock data)."""

import json
import threading
import time
from pathlib import Path

import pytest

from skillfusion.compiler.ir import Workflow
from skillfusion.compiler.pipeline import compile_task, parse_input_arg
from skillfusion.runtime.executors import ExecutorRegistry, ExecutorSpec, TransientStepError, default_executors
from skillfusion.runtime.orchestrator import Orchestrator, RunOptions
from tests.conftest import DATA

EX = {
    1: "Research a topic, create a structured report, and produce a presentation.",
    2: "Analyze this CSV and create a business report.",
    3: "Review my code, identify problems, fix approved issues, and test the results.",
    4: "Create content in English and Arabic, preserving the original meaning.",
}


def run(reg, cfg, task, inputs, tmp_path, **opts):
    res = compile_task(task, reg, [parse_input_arg(i) for i in inputs], cfg)
    assert res.workflow is not None, [d.render() for d in res.diagnostics]
    orch = Orchestrator(cfg.policy, reg.types, opts.pop("executors", None))
    return res, orch.run(res.workflow, RunOptions(run_root=tmp_path / "runs", **opts))


def checks(r):
    return {c["check"]: c["status"] for c in r.validation["checks"]}


def test_example1_research_to_presentation(example_registry, example_cfg, tmp_path):
    _, r = run(example_registry, example_cfg, EX[1], ["topic=heat pumps and the grid"], tmp_path)
    assert r.status == "completed", r.to_dict()
    assert checks(r)["citations_preserved"] == "passed"
    slides = Path(r.outputs["slides"].path).read_text()
    assert "[S1]" in slides and "[S2]" in slides and "sourdough" not in slides.lower()
    prov = r.outputs["slides"].provenance
    assert [p["step"] for p in prov][:2] == ["in_topic", "research_assistant"]
    assert any(p.get("lossy") for p in prov)  # lossy adapter recorded in provenance


def test_example1_failure_no_matching_sources(example_registry, example_cfg, tmp_path):
    _, r = run(example_registry, example_cfg, EX[1], ["topic=medieval poetry"], tmp_path)
    assert r.status == "failed"
    assert "refusing to invent" in r.nodes["research_assistant"].error
    assert r.nodes["presentation_builder"].status == "skipped"
    assert r.validation is None  # nothing validated as passed


def test_example2_values_preserved_exactly(example_registry, example_cfg, tmp_path):
    _, r = run(example_registry, example_cfg, EX[2], [f"data=@{DATA / 'sales.csv'}"], tmp_path)
    assert r.status == "completed"
    report = Path(r.outputs["report"].path).read_text()
    assert "8581.44" in report and "3600.96" in report  # exact Decimal sums
    assert checks(r)["values_preserved"] == "passed"


def test_example2_failure_bad_csv(example_registry, example_cfg, tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("region,revenue\n")
    _, r = run(example_registry, example_cfg, EX[2], [f"data=@{bad}"], tmp_path)
    assert r.status == "failed" and "no rows" in r.nodes["data_validator"].error


def test_example3_modification_requires_approval(example_registry, example_cfg, tmp_path, sample_project):
    original = (sample_project / "calc.py").read_text()
    res, r = run(example_registry, example_cfg, EX[3], [f"src:code.source=@{sample_project}"], tmp_path)
    assert r.status == "awaiting_approval"
    assert r.nodes["code_fixer"].status == "pending"
    assert not (r.run_dir / "sandbox" / "code_fixer").exists()
    r2 = Orchestrator(example_cfg.policy).run(res.workflow, RunOptions(approvals={"approve:code_fixer", "approve:test_runner"},
                                                                      resume_run=r.run_dir))
    assert r2.status == "completed", r2.to_dict()
    assert r2.nodes["code_analyzer"].attempts == 1  # reused from checkpoint, not re-run
    assert (sample_project / "calc.py").read_text() == original  # user's code untouched
    patched = (r2.run_dir / "sandbox" / "code_fixer" / "patched" / "calc.py").read_text()
    assert "except Exception:" in patched and "is None" in patched
    c = checks(r2)
    assert c["tests_passed"] == "passed" and c["approval_before_modification"] == "passed"


def test_example4_claude_guided_handoff(example_registry, example_cfg, tmp_path):
    res, r = run(example_registry, example_cfg, EX[4], [f"brief=@{DATA / 'brief.txt'}"], tmp_path)
    assert r.status == "delegated"
    hand = json.loads((r.run_dir / "handoff.json").read_text())
    assert hand["steps"][0]["node"] == "content_writer"
    assert hand["steps"][0]["expected_outputs"]["content"]["type"] == "text.content"
    assert r.nodes["translator"].status == "pending"
    mocks = DATA / "mock_claude_outputs"
    r2 = Orchestrator(example_cfg.policy).run(res.workflow, RunOptions(resume_run=r.run_dir, provided={
        "content_writer.content": str(mocks / "content_en.txt"),
        "translator.translation": str(mocks / "translation_ar.txt")}))
    assert r2.status == "completed"
    assert r2.nodes["translator"].status == "provided"  # honest: not executed by the runtime
    html = Path(r2.outputs["document"].path).read_text("utf-8")
    assert '<section lang="ar" dir="rtl">' in html and "مرحبًا" in html
    c = checks(r2)
    assert c["rtl_markup"] == "passed" and c["unicode_nfc"] == "passed"
    rev = json.loads(Path(r2.nodes["translation_reviewer"].outputs["reviewed"]["path"]).read_text("utf-8"))
    assert rev["review"]["structural_checks"]["numbers_preserved"] is True
    assert rev["review"]["semantic_equivalence"] == "not verified by this step"


def test_example4_bad_translation_fails_review(example_registry, example_cfg, tmp_path):
    res, r = run(example_registry, example_cfg, EX[4], [f"brief=@{DATA / 'brief.txt'}"], tmp_path)
    bad = tmp_path / "bad_ar.txt"
    bad.write_text("مرحبًا بكم. اتصلوا على الرقم 99 999 999.", "utf-8")  # numbers changed, paragraph dropped
    r2 = Orchestrator(example_cfg.policy).run(res.workflow, RunOptions(resume_run=r.run_dir, provided={
        "content_writer.content": str(DATA / "mock_claude_outputs" / "content_en.txt"),
        "translator.translation": str(bad)}))
    assert r2.status == "failed" and "structural review" in r2.nodes["translation_reviewer"].error


def test_resume_refuses_other_workflow(example_registry, example_cfg, tmp_path):
    _, r = run(example_registry, example_cfg, EX[2], [f"data=@{DATA / 'sales.csv'}"], tmp_path)
    other = compile_task(EX[1], example_registry, [parse_input_arg("topic=heat pumps")], example_cfg).workflow
    r2 = Orchestrator(example_cfg.policy).run(other, RunOptions(resume_run=r.run_dir))
    assert r2.status == "failed" and "fingerprint" in r2.errors[0]


def test_corrupted_checkpoint_artifact_is_recomputed(example_registry, example_cfg, tmp_path):
    res, r = run(example_registry, example_cfg, EX[2], [f"data=@{DATA / 'sales.csv'}"], tmp_path)
    Path(r.nodes["data_analyzer"].outputs["metrics"]["path"]).write_text("{}")
    r2 = Orchestrator(example_cfg.policy).run(res.workflow, RunOptions(resume_run=r.run_dir))
    assert r2.status == "completed"
    assert '"checkpoint_invalid"' in (r.run_dir / "trace.jsonl").read_text()


# ---------------------------------------------------------------- retries / timeouts / cancellation


def _custom(fn, name="data-analyze"):
    base = default_executors()
    reg = ExecutorRegistry()
    for n in base.names():
        spec = base.get(n)
        reg.register(ExecutorSpec(n, fn if n == name else spec.fn, spec.permissions))
    return reg


def test_bounded_retry_on_transient_failure(example_registry, example_cfg, tmp_path):
    calls = {"n": 0}
    real = default_executors().get("data-analyze").fn

    def flaky(ctx):
        calls["n"] += 1
        if calls["n"] == 1:
            raise TransientStepError("temporary")
        return real(ctx)

    _, r = run(example_registry, example_cfg, EX[2], [f"data=@{DATA / 'sales.csv'}"], tmp_path,
               executors=_custom(flaky))
    assert r.status == "completed" and r.nodes["data_analyzer"].attempts == 2


def test_retries_are_bounded(example_registry, example_cfg, tmp_path):
    def always(ctx):
        raise TransientStepError("down")

    _, r = run(example_registry, example_cfg, EX[2], [f"data=@{DATA / 'sales.csv'}"], tmp_path,
               executors=_custom(always))
    assert r.status == "failed" and r.nodes["data_analyzer"].attempts == 2  # retries=1 for retry-safe steps


def test_timeout(example_registry, example_cfg, tmp_path):
    def slow(ctx):
        for _ in range(100):
            time.sleep(0.05)
            ctx.check_cancel()
        return {}

    res = compile_task(EX[2], example_registry, [parse_input_arg(f"data=@{DATA / 'sales.csv'}")], example_cfg)
    wf = Workflow.from_dict(res.workflow.to_dict())
    n = wf.node("data_analyzer")
    n.error_policy.timeout_s, n.retry_safe = 0.2, False
    r = Orchestrator(example_cfg.policy, executors=_custom(slow)).run(wf, RunOptions(run_root=tmp_path / "r"))
    assert r.status == "failed" and "timed out" in r.nodes["data_analyzer"].error
    assert r.nodes["business_report_writer"].status == "skipped"


def test_cancellation(example_registry, example_cfg, tmp_path):
    ev = threading.Event()

    def cancelling(ctx):
        ev.set()
        raise TransientStepError("interrupted")

    opts = RunOptions(run_root=tmp_path / "r", cancel=ev)
    res = compile_task(EX[2], example_registry, [parse_input_arg(f"data=@{DATA / 'sales.csv'}")], example_cfg)
    r = Orchestrator(example_cfg.policy, executors=_custom(cancelling)).run(res.workflow, opts)
    assert r.status == "cancelled"
    assert r.nodes["business_report_writer"].status in ("cancelled", "skipped")


def test_parallel_independent_steps(example_registry, example_cfg, tmp_path):
    """Two branches that only share an input run concurrently."""
    from skillfusion.compiler.pipeline import compile_spec

    spec = {"name": "par", "inputs": {"t": {"type": "text.topic", "value": "heat pumps"}},
            "steps": [{"id": "a", "skill": "research-assistant", "inputs": {"topic": "$inputs.t"}},
                      {"id": "b", "skill": "research-assistant", "inputs": {"topic": "$inputs.t"}}],
            "outputs": {"a": "a.findings", "b": "b.findings"}}
    res = compile_spec(spec, example_registry, example_cfg)
    starts = {}
    real = default_executors().get("fixture-research").fn

    def timed(ctx):
        starts[ctx.node_id] = time.perf_counter()
        time.sleep(0.3)
        return real(ctx)

    t0 = time.perf_counter()
    r = Orchestrator(example_cfg.policy, executors=_custom(timed, "fixture-research")).run(
        res.workflow, RunOptions(run_root=tmp_path / "r", max_workers=4))
    assert r.status == "completed"
    assert abs(starts["a"] - starts["b"]) < 0.25 and time.perf_counter() - t0 < 0.55


@pytest.mark.parametrize("n", [1, 2, 3, 4])
def test_all_examples_produce_valid_ir(example_registry, example_cfg, n, sample_project):
    inputs = {1: ["topic=heat pumps"], 2: [f"data=@{DATA / 'sales.csv'}"],
              3: [f"src:code.source=@{sample_project}"], 4: [f"brief=@{DATA / 'brief.txt'}"]}[n]
    res = compile_task(EX[n], example_registry, [parse_input_arg(i) for i in inputs], example_cfg)
    from skillfusion.compiler.pipeline import validate_ir

    assert validate_ir(res.workflow) == []
