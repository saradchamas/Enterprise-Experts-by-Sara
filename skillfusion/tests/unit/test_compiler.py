import json

import pytest

from skillfusion.compiler.ir import Edge, Workflow
from skillfusion.compiler.pipeline import (
    CompileOptions,
    check_structure,
    compile_spec,
    compile_task,
    parse_input_arg,
    validate_ir,
)
from skillfusion.compiler.planner import InputSpec
from skillfusion.config import Config
from skillfusion.diagnostics import has_errors
from skillfusion.manifests.registry import SkillRegistry
from skillfusion.security.policy import Policy
from tests.conftest import DATA, make_config, write_skill

EX1 = "Research a topic, create a structured report, and produce a presentation."
EX2 = "Analyze this CSV and create a business report."


def codes(res):
    return {d.code for d in res.diagnostics}


def skills(res):
    return {n.skill for n in res.workflow.nodes if n.kind == "skill"}


def topic():
    return [InputSpec("topic", "text.plain", "heat pumps")]


def test_example1_selects_minimal_chain(example_registry, example_cfg):
    res = compile_task(EX1, example_registry, topic(), example_cfg)
    assert res.status == "ok", [d.render() for d in res.diagnostics]
    assert skills(res) == {"research-assistant", "evidence-validator", "report-writer", "presentation-builder"}
    assert "pdf-generator" not in skills(res)  # no unnecessary skills
    wf = res.workflow
    assert set(wf.outputs) == {"slides", "report"}
    adapters = [n.adapter for n in wf.nodes if n.kind == "adapter"]
    assert adapters == ["markdown-to-outline"]
    assert any(e.lossy for e in wf.edges)
    assert "SF206" in codes(res)  # lossy conversion disclosed
    assert validate_ir(wf) == []


def test_compile_is_deterministic(example_registry, example_cfg):
    a = compile_task(EX1, example_registry, topic(), example_cfg).workflow
    b = compile_task(EX1, example_registry, topic(), example_cfg).workflow
    assert a.fingerprint() == b.fingerprint()


def test_no_lossy_option_blocks_lossy_route(example_registry, example_cfg):
    res = compile_task(EX1, example_registry, topic(), example_cfg, CompileOptions(allow_lossy=False))
    assert res.status == "error" and "SF302" in codes(res)


def test_missing_input_is_reported_not_invented(example_registry, example_cfg):
    res = compile_task(EX1, example_registry, [], example_cfg)
    assert res.status == "error"
    d = next(d for d in res.diagnostics if d.code == "SF302")
    assert "text.topic" in d.message and "--input" in (d.hint or "")


def test_example2_uses_adapter_for_csv(example_registry, example_cfg):
    res = compile_task(EX2, example_registry, [parse_input_arg(f"data=@{DATA / 'sales.csv'}")], example_cfg)
    assert res.status == "ok"
    assert skills(res) == {"data-validator", "data-analyzer", "business-report-writer"}
    assert [n.adapter for n in res.workflow.nodes if n.kind == "adapter"] == ["csv-to-records"]


def test_single_skill_detected(example_registry, example_cfg, tmp_path):
    doc = tmp_path / "r.md"
    doc.write_text("# R\n")
    res = compile_task("Turn my report into a PDF", example_registry,
                       [parse_input_arg(f"doc:document.markdown=@{doc}")], example_cfg)
    assert res.workflow.composition == "single-skill"
    assert "SF305" in codes(res)
    assert skills(res) == {"pdf-generator"}


def test_unknown_goal_and_no_goal(example_registry, example_cfg):
    assert "SF301" in codes(compile_task("frobnicate the zorp", example_registry, [], example_cfg))
    assert "SF203" in codes(compile_task("x", example_registry, [], example_cfg, CompileOptions(goals=["no.such"])))
    assert compile_task("hello", example_registry, [], example_cfg).workflow is None


def test_parallel_levels(example_registry, example_cfg):
    res = compile_task("Review my code, identify problems, fix approved issues, and test the results.",
                       example_registry, [parse_input_arg(f"src:code.source=@{DATA / 'sample_project'}")], example_cfg)
    assert res.status == "needs-approval"
    flat = [n for lv in res.levels for n in lv]
    assert flat.index("approve_code_fixer") < flat.index("code_fixer")
    assert flat.index("code_fixer") < flat.index("test_runner") < flat.index("review_summarizer")
    fixer = res.workflow.node("code_fixer")
    assert fixer.requires_approval == ["approve:code_fixer"]


def test_explicit_spec_with_adapter_insertion(example_registry, example_cfg):
    spec = {"name": "spec-flow", "inputs": {"topic": {"type": "text.topic", "value": "heat pumps"}},
            "steps": [{"id": "r", "skill": "research-assistant", "inputs": {"topic": "$inputs.topic"}},
                      {"id": "v", "skill": "evidence-validator", "inputs": {"findings": "r.findings"}},
                      {"id": "deck", "skill": "presentation-builder", "inputs": {"outline": "v.validated"}}],
            "outputs": {"deck": "deck.slides"}}
    res = compile_spec(spec, example_registry, example_cfg)
    assert res.status == "ok", [d.render() for d in res.diagnostics]
    assert [n.adapter for n in res.workflow.nodes if n.kind == "adapter"] == ["findings-to-markdown",
                                                                            "markdown-to-outline"]


def test_spec_errors(example_registry, example_cfg):
    base = {"name": "bad", "inputs": {"t": {"type": "text.topic", "value": "x"}}, "outputs": {}}
    r = compile_spec({**base, "steps": [{"id": "a", "skill": "nope"}]}, example_registry, example_cfg)
    assert "SF322" in codes(r)
    r = compile_spec({**base, "steps": [{"id": "a", "skill": "pdf-generator", "inputs": {"document": "$inputs.t"}}],
                      "outputs": {"pdf": "a.pdf"}}, example_registry, example_cfg)
    assert "SF207" in codes(r)  # text.topic is not a document.markdown and no adapter exists
    r = compile_spec({**base, "steps": [{"id": "a", "skill": "pdf-generator"}], "outputs": {"pdf": "a.pdf"}},
                     example_registry, example_cfg)
    assert "SF317" in codes(r)  # required input not connected


def test_cycle_detection(example_registry, example_cfg):
    spec = {"name": "loop", "inputs": {},
            "steps": [{"id": "a", "skill": "evidence-validator", "inputs": {"findings": "b.validated"}},
                      {"id": "b", "skill": "evidence-validator", "inputs": {"findings": "a.validated"}}],
            "outputs": {"x": "a.validated"}}
    res = compile_spec(spec, example_registry, example_cfg)
    assert "SF319" in codes(res)
    d = next(d for d in res.diagnostics if d.code == "SF319")
    assert "a" in d.message and "b" in d.message


def test_ambiguous_mapping_and_bad_ports(example_registry):
    res = compile_task(EX1, example_registry, topic(), Config(project_dir=example_registry.discovery.roots[0].path))
    wf = Workflow.from_dict(res.workflow.to_dict())
    wf.edges.append(Edge("in_topic.value", "presentation_builder.outline", "text.plain"))
    wf.edges.append(Edge("in_topic.value", "presentation_builder.nope", "text.plain"))
    diags = []
    check_structure(wf, example_registry, diags)
    c = {d.code for d in diags}
    assert {"SF316", "SF315", "SF207"} <= c


def test_version_conflict(example_registry):
    res = compile_task(EX1, example_registry, topic(), None)
    wf = Workflow.from_dict(res.workflow.to_dict())
    rb = wf.node("report_writer")
    rb.inputs["findings"] = "research.findings.validated@2"
    ev = wf.node("evidence_validator")
    ev.outputs["validated"] = "research.findings.validated@1"
    diags = []
    check_structure(wf, example_registry, diags)
    assert "SF208" in {d.code for d in diags}


def test_unregistered_executor_and_deterministic_only(tmp_path):
    base = tmp_path / "skills"
    write_skill(base, "ghost", "Makes PDF.", manifest={
        "inputs": [{"name": "document", "type": "document.markdown"}],
        "outputs": [{"name": "pdf", "type": "application.pdf"}], "executor": "builtin:not-registered"})
    write_skill(base, "delegate", "Writes PDF via Claude.", manifest={
        "inputs": [{"name": "document", "type": "document.markdown"}],
        "outputs": [{"name": "pdf", "type": "application.pdf"}], "executor": "claude"})
    cfg = make_config(tmp_path, [base], [base], include_default_locations=False)
    reg = SkillRegistry.from_config(cfg, use_cache=False)
    doc = tmp_path / "d.md"
    doc.write_text("# x\n")
    inp = [parse_input_arg(f"doc:document.markdown=@{doc}")]
    spec = {"name": "g", "inputs": {"doc": {"type": "document.markdown", "path": str(doc)}},
            "steps": [{"id": "g", "skill": "ghost", "inputs": {"document": "$inputs.doc"}}], "outputs": {"pdf": "g.pdf"}}
    assert "SF309" in codes(compile_spec(spec, reg, cfg))
    spec["steps"][0]["skill"] = "delegate"
    r = compile_spec(spec, reg, cfg, CompileOptions(deterministic_only=True))
    assert "SF310" in codes(r)
    r = compile_spec(spec, reg, cfg)
    assert "SF311" in codes(r) and r.status in ("ok", "needs-approval")
    assert inp


def test_inferred_contracts_warn_or_fail(tmp_path):
    base = tmp_path / "skills"
    write_skill(base, "pdf-maker", "Creates a PDF from a markdown report. Use for PDFs.")
    cfg = make_config(tmp_path, [base], [base], include_default_locations=False)
    reg = SkillRegistry.from_config(cfg, use_cache=False)
    doc = tmp_path / "d.md"
    doc.write_text("# x\n")
    spec = {"name": "p", "inputs": {"doc": {"type": "text.plain", "path": str(doc)}},
            "steps": [{"id": "p", "skill": "pdf-maker", "inputs": {"request": "$inputs.doc"}}],
            "outputs": {"pdf": "p.out_0"}}
    r = compile_spec(spec, reg, cfg)
    assert "SF312" in codes(r) and not any(d.code == "SF312" and d.severity.value == "error" for d in r.diagnostics)
    cfg.policy = Policy(require_verified_contracts=True)
    r = compile_spec(spec, reg, cfg)
    assert any(d.code == "SF312" and d.severity.value == "error" for d in r.diagnostics)


def test_missing_tools_reported(example_registry, example_cfg):
    from skillfusion.compiler.pipeline import finish

    res = compile_task(EX2, example_registry, [parse_input_arg(f"data=@{DATA / 'sales.csv'}")], example_cfg)
    s = example_registry.get("data-analyzer")
    s.manifest.tools = ["Bash(python *)"]
    diags = []
    r = finish(res.workflow, example_registry, example_cfg.policy, CompileOptions(), diags, available_tools=["Read"])
    assert "SF308" in {d.code for d in r.diagnostics}
    s.manifest.tools = []


def test_parse_input_arg(tmp_path):
    f = tmp_path / "x.csv"
    f.write_text("a\n1\n")
    i = parse_input_arg(f"data=@{f}")
    assert i.type == "text.csv" and i.is_path
    i = parse_input_arg("notes:text.content!confidential=hello")
    assert (i.name, i.type, i.sensitivity, i.value) == ("notes", "text.content", "confidential", "hello")
    assert parse_input_arg(f"d=@{tmp_path}").type == "fs.directory"
    for bad in ("novalue", "Bad=1", f"x=@{tmp_path / 'missing'}"):
        with pytest.raises(ValueError):
            parse_input_arg(bad)


def test_ir_roundtrip(example_registry, example_cfg):
    wf = compile_task(EX1, example_registry, topic(), example_cfg).workflow
    again = Workflow.from_dict(json.loads(json.dumps(wf.to_dict())))
    assert again.fingerprint() == wf.fingerprint()
    assert not has_errors([])


def test_inferred_noise_skill_does_not_beat_verified_chain(tmp_path):
    """Regression: a low-confidence inferred contract must not displace a verified multi-step plan."""
    from tests.conftest import EXAMPLE_SKILLS

    noise = tmp_path / "noise"
    write_skill(noise, "quick-report", "Writes a report document from any text request.")
    cfg = make_config(tmp_path, [EXAMPLE_SKILLS, noise], [EXAMPLE_SKILLS], include_default_locations=False)
    reg = SkillRegistry.from_config(cfg, use_cache=False)
    assert reg.get("quick-report").manifest.provenance.method == "inferred"
    res = compile_task(EX1, reg, topic(), cfg)
    assert "quick-report" not in skills(res)
    # ...but with no verified alternative the inferred skill is used, with a warning.
    res2 = compile_task("create a report", reg, [InputSpec("notes", "text.plain", "x")], cfg)
    assert skills(res2) == {"quick-report"} and "SF312" in codes(res2)


def test_planner_scales_without_blowup(tmp_path):
    import time

    from tests.conftest import EXAMPLE_SKILLS

    noise = tmp_path / "noise"
    words = "report slides pdf research translate code test csv content arabic summary".split()
    for i in range(300):
        write_skill(noise, f"noise-{i:03d}", " ".join(words[(i + k) % len(words)] for k in range(6)) + ".")
    cfg = make_config(tmp_path, [EXAMPLE_SKILLS, noise], [EXAMPLE_SKILLS], include_default_locations=False)
    reg = SkillRegistry.from_config(cfg, use_cache=False)
    t = time.perf_counter()
    res = compile_task(EX1, reg, topic(), cfg)
    assert time.perf_counter() - t < 5.0
    assert skills(res) == {"research-assistant", "evidence-validator", "report-writer", "presentation-builder"}
