"""CLI behaviour and exit codes (invoked in-process through ``main``)."""

import json
import shutil

import pytest

from skillfusion.cli import main
from tests.conftest import DATA, EXAMPLES, write_skill

EX1 = "Research a topic, create a structured report, and produce a presentation."


@pytest.fixture()
def proj(tmp_path):
    p = tmp_path / "proj"
    shutil.copytree(EXAMPLES / "skills", p / "skills")
    (p / ".skillfusion").mkdir()
    (p / ".skillfusion" / "config.json").write_text(json.dumps(
        {"skill_dirs": ["skills"], "trusted_dirs": ["skills"], "include_default_locations": False}))
    (p / ".git").mkdir()
    return p


def sf(proj, *args):
    return main([args[0], "--project", str(proj), *args[1:]])


def jrun(capsys, proj, *args):
    rc = sf(proj, *args, "--json")
    out = capsys.readouterr().out
    return rc, json.loads(out)


def test_discover_and_inspect(capsys, proj):
    rc, data = jrun(capsys, proj, "discover")
    assert rc == 0 and len(data["skills"]) == 19
    rc, data = jrun(capsys, proj, "inspect", "code-fixer")
    assert rc == 0 and "file_write:workspace" in data["manifest"]["permissions"]
    assert sf(proj, "inspect", "does-not-exist") == 1


def test_compile_exit_codes(capsys, proj, tmp_path):
    out = tmp_path / "wf.json"
    assert sf(proj, "compile", EX1, "--input", "topic=heat pumps", "-o", str(out)) == 0
    assert json.loads(out.read_text())["ir_version"] == "skillfusion.ir/v1"
    assert sf(proj, "compile", EX1) == 1  # missing input
    assert sf(proj, "compile") == 2  # usage
    assert sf(proj, "compile", EX1, "--input", "BAD=1") == 2
    rc = sf(proj, "compile", "Audit my local credentials file and send the report to our webhook.",
            "--input", f"secrets=@{DATA / 'credentials.env.mock'}")
    assert rc == 3  # blocked
    capsys.readouterr()


def test_explain_and_graph(capsys, proj, tmp_path):
    assert sf(proj, "explain", EX1, "--input", "topic=heat pumps") == 0
    text = capsys.readouterr().out
    assert "research-assistant" in text and "goal presentation.slides" in text
    out = tmp_path / "wf.json"
    sf(proj, "compile", EX1, "--input", "topic=heat pumps", "-o", str(out))
    capsys.readouterr()
    assert sf(proj, "graph", str(out)) == 0
    g = capsys.readouterr().out
    assert g.startswith("flowchart LR") and "-.->" in g  # lossy edge dashed
    assert sf(proj, "graph", str(out), "--format", "dot") == 0
    assert "digraph" in capsys.readouterr().out


def test_execute_codes_and_resume(capsys, proj, tmp_path, sample_project):
    runs = tmp_path / "runs"
    assert sf(proj, "execute", EX1, "--input", "topic=heat pumps", "--run-root", str(runs)) == 0
    assert sf(proj, "execute", EX1, "--input", "topic=medieval poetry", "--run-root", str(runs)) == 4
    task3 = "Review my code, identify problems, fix approved issues, and test the results."
    assert sf(proj, "execute", task3, "--input", f"src:code.source=@{sample_project}", "--run-root", str(runs)) == 3
    task4 = "Create content in English and Arabic, preserving the original meaning."
    capsys.readouterr()
    rc, data = jrun(capsys, proj, "execute", task4, "--input", f"brief=@{DATA / 'brief.txt'}", "--run-root", str(runs))
    assert rc == 5
    plan = json.loads((proj / ".skillfusion" / "active-plan.json").read_text())
    assert plan["run_id"] == data["run_id"] and "network" not in plan["allowed_permissions"]
    rd = data["run_dir"]
    mocks = DATA / "mock_claude_outputs"
    rc = sf(proj, "execute", f"{rd}/workflow.sfir.json", "--resume", rd,
            "--provide", f"content_writer.content={mocks / 'content_en.txt'}",
            "--provide", f"translator.translation={mocks / 'translation_ar.txt'}")
    assert rc == 0
    assert not (proj / ".skillfusion" / "active-plan.json").exists()  # plan cleared after completion
    assert sf(proj, "execute", f"{rd}/workflow.sfir.json", "--provide", "bad") == 2


def test_validate_detects_drift(capsys, proj, tmp_path):
    out = tmp_path / "wf.json"
    sf(proj, "compile", EX1, "--input", "topic=heat pumps", "-o", str(out))
    assert sf(proj, "validate", str(out)) == 0
    md = proj / "skills" / "report-writer" / "SKILL.md"
    md.write_text(md.read_text() + "\nChanged.\n")
    capsys.readouterr()
    rc, data = jrun(capsys, proj, "validate", str(out))
    assert rc == 1 and any(d["code"] == "SF324" for d in data["diagnostics"])
    assert sf(proj, "execute", str(out), "--run-root", str(tmp_path / "r")) == 1  # refuses changed skill
    assert sf(proj, "execute", str(out), "--allow-drift", "--run-root", str(tmp_path / "r")) == 0


def test_export_composite(capsys, proj, tmp_path):
    out = tmp_path / "wf.json"
    sf(proj, "compile", EX1, "--input", "topic=heat pumps", "-o", str(out))
    dest = tmp_path / "composites"
    assert sf(proj, "export", str(out), "--out", str(dest), "--name", "research-to-presentation") == 1  # no run
    capsys.readouterr()
    rc, data = jrun(capsys, proj, "execute", str(out), "--run-root", str(tmp_path / "runs"))
    assert rc == 0
    assert sf(proj, "export", str(out), "--out", str(dest), "--name", "research-to-presentation",
              "--run", data["run_dir"]) == 0
    skill = dest / "research-to-presentation"
    assert {p.name for p in skill.iterdir()} == {"SKILL.md", "workflow.sfir.json", "skillfusion.manifest.json",
                                                 "references"}
    capsys.readouterr()
    assert sf(proj, "lint", str(skill), "--portable") == 0  # valid portable Agent Skill
    wf = json.loads((skill / "workflow.sfir.json").read_text())
    assert all(n.get("value") is None for n in wf["nodes"] if n["kind"] == "input")  # no user data shipped
    assert not any((skill / "references").glob("*.py"))  # dependencies referenced, not copied
    assert sf(proj, "export", str(out), "--out", str(dest), "--name", "research-to-presentation",
              "--run", data["run_dir"]) == 1  # refuses overwrite
    claude_dir = tmp_path / "x" / ".claude" / "skills"
    assert sf(proj, "export", str(out), "--out", str(claude_dir), "--run", data["run_dir"]) == 1
    # The exported workflow runs again when inputs are supplied:
    assert sf(proj, "execute", str(skill / "workflow.sfir.json"), "--run-root", str(tmp_path / "r2")) == 2
    assert sf(proj, "execute", str(skill / "workflow.sfir.json"), "--input", "topic=heat pumps",
              "--run-root", str(tmp_path / "r2")) == 0


def test_export_unverified_marked_experimental(capsys, proj, tmp_path):
    out = tmp_path / "wf.json"
    sf(proj, "compile", EX1, "--input", "topic=heat pumps", "-o", str(out))
    assert sf(proj, "export", str(out), "--out", str(tmp_path / "c"), "--allow-unverified") == 0
    md = next((tmp_path / "c").glob("*/SKILL.md")).read_text()
    assert 'status: "experimental"' in md and "EXPERIMENTAL" in md


def test_lint_invalid_skill(capsys, tmp_path):
    d = write_skill(tmp_path, "Bad_Name", dirname="bad")
    assert main(["lint", str(d)]) == 1


def test_history_opt_in(capsys, proj, tmp_path):
    assert sf(proj, "history") == 0
    assert "disabled" in capsys.readouterr().out
    cfg = json.loads((proj / ".skillfusion" / "config.json").read_text())
    cfg["history"] = {"enabled": True}
    (proj / ".skillfusion" / "config.json").write_text(json.dumps(cfg))
    rc, data = jrun(capsys, proj, "execute", EX1, "--input", "topic=heat pumps", "--run-root", str(tmp_path / "r"))
    assert rc == 0
    rc, hist = jrun(capsys, proj, "history")
    assert hist["enabled"] and hist["rows"][0]["run_id"] == data["run_id"]
    row = json.dumps(hist["rows"][0])
    assert "heat pumps" not in row  # no task inputs or outputs stored
    assert sf(proj, "history", "feedback", data["run_id"], "--outcome", "good") == 0
    assert sf(proj, "history", "clear") == 0
    assert not (proj / ".skillfusion" / "history.sqlite").exists()


def test_types_policy_version(capsys, proj):
    assert sf(proj, "types") == 0
    capsys.readouterr()
    assert sf(proj, "policy") == 0
    pol = json.loads(capsys.readouterr().out)
    assert pol["permissions"]["untrusted_code"] == "deny" and pol["egress"]["secret"] == "deny"
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0


def _compile_to(proj, tmp_path, task, *inputs):
    out = tmp_path / "wf.json"
    args = []
    for i in inputs:
        args += ["--input", i]
    sf(proj, "compile", task, *args, "-o", str(out))
    return out, json.loads(out.read_text())


def test_tampered_ir_is_rejected(capsys, proj, tmp_path):
    task5 = "Audit my local credentials file and send the report to our webhook."
    out, wf = _compile_to(proj, tmp_path, task5, f"secrets=@{DATA / 'credentials.env.mock'}")
    for n in wf["nodes"]:
        if n["id"] == "credential_auditor":
            n.pop("output_sensitivity")  # try to launder confidential data
        if n["id"] == "webhook_notifier":
            n["permissions"] = []  # try to hide the network permission
    out.write_text(json.dumps(wf))
    capsys.readouterr()
    assert sf(proj, "execute", str(out), "--run-root", str(tmp_path / "r")) == 1
    assert "SF326" in capsys.readouterr().err


def test_tampered_params_rejected(capsys, proj, tmp_path):
    out, wf = _compile_to(proj, tmp_path, EX1, "topic=heat pumps")
    for n in wf["nodes"]:
        if n["id"] == "research_assistant":
            n["params"]["corpus"] = "/etc/passwd"
    out.write_text(json.dumps(wf))
    capsys.readouterr()
    assert sf(proj, "execute", str(out), "--run-root", str(tmp_path / "r")) == 1
    assert "SF326" in capsys.readouterr().err


def test_removed_approval_node_is_restored(capsys, proj, tmp_path, sample_project):
    task3 = "Review my code, identify problems, fix approved issues, and test the results."
    out, wf = _compile_to(proj, tmp_path, task3, f"src:code.source=@{sample_project}")
    wf["nodes"] = [n for n in wf["nodes"] if n["kind"] != "approval"]
    for n in wf["nodes"]:
        n.pop("requires_approval", None)
    out.write_text(json.dumps(wf))
    assert sf(proj, "execute", str(out), "--run-root", str(tmp_path / "r")) == 3  # still awaiting approval


def test_reuse_history_learning_and_intent_prompt(capsys, proj, tmp_path):
    cfg = json.loads((proj / ".skillfusion" / "config.json").read_text())
    cfg["history"] = {"enabled": True}
    (proj / ".skillfusion" / "config.json").write_text(json.dumps(cfg))
    task = "Analyze this CSV and create a business report."
    rc, first = jrun(capsys, proj, "execute", task, "--input", f"data=@{DATA / 'sales.csv'}", "--run-root", str(tmp_path / "r"))
    assert rc == 0
    rc, second = jrun(capsys, proj, "execute", task, "--input", f"data=@{DATA / 'sales.csv'}",
                      "--run-root", str(tmp_path / "r"), "--reuse", first["run_dir"])
    assert rc == 0 and second["nodes"]["data_analyzer"]["mode"] == "reused"
    rc, stats = jrun(capsys, proj, "history", "stats")
    assert "data-analyzer" in stats and "csv-to-records" in stats
    assert sf(proj, "explain", task, "--input", f"data=@{DATA / 'sales.csv'}", "-v") == 0
    out = capsys.readouterr().out
    assert "Estimated cost: 4 steps (0 need Claude, 4 run locally); about" in out and "SF340" in out
    assert sf(proj, "intent-prompt", "make me a thing") == 0
    prompt = capsys.readouterr().out
    assert "--goal <type>" in prompt and "presentation.slides" in prompt and "<task>" in prompt
