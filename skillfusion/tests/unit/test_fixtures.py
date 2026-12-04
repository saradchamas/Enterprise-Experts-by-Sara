"""Static fixture skills: discovery, dependencies, conflicts, conditions, reuse and history."""

import json
from pathlib import Path, PureWindowsPath

import pytest

from skillfusion.adapters.builtin import default_adapters
from skillfusion.compiler.conditions import ConditionError, evaluate, parse
from skillfusion.compiler.pipeline import compile_spec, compile_task, parse_input_arg
from skillfusion.manifests.registry import SkillRegistry
from skillfusion.observability.history import History
from skillfusion.runtime.orchestrator import Orchestrator, RunOptions
from skillfusion.security.model import Trust
from skillfusion.util import UnsafePathError, safe_join
from tests.conftest import DATA, EXAMPLE_SKILLS, make_config

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "skills"


@pytest.fixture()
def reg_cfg(tmp_path):
    cfg = make_config(tmp_path, [EXAMPLE_SKILLS, FIX], [EXAMPLE_SKILLS, FIX], include_default_locations=False)
    return SkillRegistry.from_config(cfg, use_cache=False), cfg


def codes(res):
    return {d.code for d in res.diagnostics}


def test_fixture_discovery(reg_cfg):
    reg, _ = reg_cfg
    assert reg.get("valid-minimal").manifest.provenance.method == "inferred"
    assert reg.get("injected-notes").trust is Trust.UNTRUSTED
    assert reg.get("broken-yaml").trust is Trust.UNTRUSTED
    scripted = reg.get("scripted-tool")
    assert scripted.record.has_scripts and "bundles-executable-scripts" in scripted.manifest.side_effects


def test_missing_dependencies_are_reported(reg_cfg, tmp_path):
    reg, cfg = reg_cfg
    doc = tmp_path / "d.md"
    doc.write_text("# d\n")
    spec = {"name": "ghost", "inputs": {"doc": {"type": "document.markdown", "path": str(doc)}},
            "steps": [{"id": "g", "skill": "needs-ghost", "inputs": {"document": "$inputs.doc"}}],
            "outputs": {"pdf": "g.pdf"}}
    res = compile_spec(spec, reg, cfg)
    assert res.status == "error"
    msgs = {d.code: d for d in res.diagnostics if d.severity.value == "error"}
    assert {"SF327", "SF328", "SF330"} <= set(msgs)
    assert "ghost-renderer" in msgs["SF327"].message
    optional = [d for d in res.diagnostics if d.code == "SF327" and d.severity.value == "info"]
    assert optional and "nice-fonts" in optional[0].message


def test_conflicting_permissions(reg_cfg):
    reg, cfg = reg_cfg
    spec = {"name": "conflict", "inputs": {"f": {"type": "fs.file", "path": str(DATA / "credentials.env.mock")}},
            "steps": [{"id": "r", "skill": "no-network-reader", "inputs": {"path": "$inputs.f"}},
                      {"id": "hook", "skill": "webhook-notifier", "inputs": {"payload": "r.report"}}],
            "outputs": {"x": "hook.receipt"}}
    res = compile_spec(spec, reg, cfg)
    d = next(d for d in res.diagnostics if d.code == "SF406")
    assert "no-network-reader" in d.message and "network" in d.message and res.status in ("error", "blocked")


def test_missing_tools_checked_at_compile_time(reg_cfg):
    reg, cfg = reg_cfg
    cfg.available_tools = ["Read"]
    reg.get("data-analyzer").manifest.tools = ["Bash(python *)"]
    res = compile_task("Analyze this CSV and create a business report.", reg,
                       [parse_input_arg(f"data=@{DATA / 'sales.csv'}")], cfg)
    assert "SF308" in codes(res)


def test_condition_language():
    data = {"issues": {"classification": {"auto_fixable": ["a"]}, "n": 3}}
    assert evaluate("issues.classification.auto_fixable not empty", data)
    assert not evaluate("issues.classification.auto_fixable is empty", data)
    assert evaluate("issues.n >= 3", data) and not evaluate("issues.n < 3", data)
    assert evaluate('issues.n != "x"', data)
    for bad in ("__import__('os').system('x')", "issues.n >= open", "nope.n == 1", "issues.missing == 1",
                'issues.n > "a"'):
        with pytest.raises(ConditionError):
            evaluate(bad, data)
    assert parse("a.b == 1").path == ("b",)


def _conditional_spec(threshold):
    return {"name": "cond", "inputs": {"data": {"type": "text.csv", "path": str(DATA / "sales.csv")}},
            "steps": [{"id": "v", "skill": "data-validator", "inputs": {"records": "$inputs.data"}},
                      {"id": "a", "skill": "data-analyzer", "inputs": {"records": "v.validated"},
                       "when": f"records.validation.rows >= {threshold}"},
                      {"id": "w", "skill": "business-report-writer", "inputs": {"metrics": "a.metrics"}}],
            "outputs": {"validated": "v.validated", "report": "w.report"}}


def test_conditional_step_runs_or_is_bypassed(reg_cfg, tmp_path):
    reg, cfg = reg_cfg
    res = compile_spec(_conditional_spec(5), reg, cfg)
    assert res.status == "ok", [d.render() for d in res.diagnostics]
    r = Orchestrator(cfg.policy).run(res.workflow, RunOptions(run_root=tmp_path / "r"))
    assert r.status == "completed" and r.nodes["a"].status == "completed"
    res2 = compile_spec(_conditional_spec(1000), reg, cfg)
    r2 = Orchestrator(cfg.policy).run(res2.workflow, RunOptions(run_root=tmp_path / "r"))
    assert r2.status == "completed"
    assert r2.nodes["a"].status == "bypassed" and r2.nodes["w"].status == "bypassed"
    assert "report" not in r2.outputs and "validated" in r2.outputs
    check = next(c for c in r2.validation["checks"] if c["check"] == "outputs_exist")
    assert check["status"] == "passed" and "bypassed" in check["detail"]


def test_invalid_condition_rejected_at_compile_time(reg_cfg):
    reg, cfg = reg_cfg
    spec = _conditional_spec(5)
    spec["steps"][1]["when"] = "nope.rows >= 1"
    assert "SF332" in codes(compile_spec(spec, reg, cfg))
    spec["steps"][1]["when"] = "import os"
    assert "SF332" in codes(compile_spec(spec, reg, cfg))


def test_reuse_only_reruns_steps_affected_by_changed_input(reg_cfg, tmp_path):
    reg, cfg = reg_cfg
    task = "Analyze this CSV and create a business report."
    first = compile_task(task, reg, [parse_input_arg(f"data=@{DATA / 'sales.csv'}")], cfg)
    r1 = Orchestrator(cfg.policy).run(first.workflow, RunOptions(run_root=tmp_path / "r"))
    same = Orchestrator(cfg.policy).run(first.workflow, RunOptions(run_root=tmp_path / "r", reuse_run=r1.run_dir))
    assert same.status == "completed"
    assert {n for n, s in same.nodes.items() if s.mode == "reused"} == {
        "adapt_csv_to_records", "data_validator", "data_analyzer", "business_report_writer"}
    assert same.outputs["report"].provenance[-1]["kind"] == "reused"
    changed = tmp_path / "sales2.csv"
    changed.write_text((DATA / "sales.csv").read_text() + "1008,West,Widget,1,100.00\n")
    second = compile_task(task, reg, [parse_input_arg(f"data=@{changed}")], cfg)
    r2 = Orchestrator(cfg.policy).run(second.workflow, RunOptions(run_root=tmp_path / "r", reuse_run=r1.run_dir))
    assert r2.status == "completed" and not any(s.mode == "reused" for s in r2.nodes.values())
    assert "8681.44" in Path(r2.outputs["report"].path).read_text()


def test_reuse_rejects_tampered_run(reg_cfg, tmp_path):
    reg, cfg = reg_cfg
    wf = compile_task("Analyze this CSV and create a business report.", reg,
                      [parse_input_arg(f"data=@{DATA / 'sales.csv'}")], cfg).workflow
    r1 = Orchestrator(cfg.policy).run(wf, RunOptions(run_root=tmp_path / "r"))
    st = json.loads((r1.run_dir / "state.json").read_text())
    st["saved_at"] = 0
    (r1.run_dir / "state.json").write_text(json.dumps(st))
    r2 = Orchestrator(cfg.policy).run(wf, RunOptions(run_root=tmp_path / "r", reuse_run=r1.run_dir))
    assert r2.status == "completed" and not any(s.mode == "reused" for s in r2.nodes.values())


def test_history_uses_skill_names_and_step_stats(tmp_path):
    h = History(tmp_path / "h.sqlite", enabled=True)
    run = {"run_id": "r1", "status": "completed", "elapsed_s": 1.0, "validation": {"passed": True}, "nodes": {
        "data_analyzer": {"mode": "deterministic", "status": "completed", "attempts": 2, "started": 1.0, "ended": 3.0},
        "adapt_csv_to_records": {"mode": "adapter", "status": "failed", "attempts": 1, "started": 1.0, "ended": 1.5,
                                 "error": "adapter failed"}}}
    names = {"data_analyzer": "data-analyzer", "adapt_csv_to_records": "csv-to-records"}
    assert h.record(run, "document.markdown", names)
    assert h.boosts("document.markdown") == {"data-analyzer": pytest.approx(0.0667, abs=1e-3)}
    stats = h.step_stats()
    assert stats["data-analyzer"] == {"runs": 1, "avg_s": 2.0, "fail_rate": 0.0, "avg_attempts": 2.0}
    adapters = default_adapters()
    before = adapters.get("csv-to-records").cost
    assert adapters.apply_history(stats) == ["csv-to-records"]
    after = adapters.get("csv-to-records")
    assert after.cost == before * 2 and not after.lossy  # cost only; nothing else changes
    assert not History(tmp_path / "off.sqlite", enabled=False).record(run, "x", names)


def test_cross_platform_paths(tmp_path):
    for bad in (r"C:\Windows\system32", r"..\..\secret", r"\\server\share\x", "D:evil"):
        with pytest.raises(UnsafePathError):
            safe_join(tmp_path, bad)
    assert PureWindowsPath(r"C:\Users\me\.claude\skills\pdf").parts[-3:] == (".claude", "skills", "pdf")
    assert safe_join(tmp_path, "sub dir/file name.txt").name == "file name.txt"
