from skillfusion.discovery.frontmatter import parse_allowed_tools, split_frontmatter, validate_frontmatter


def codes(diags):
    return {d.code for d in diags}


def fm(text):
    data, _, diags = split_frontmatter(text)
    return data, diags


def test_valid_minimal():
    data, diags = fm("---\nname: pdf-tools\ndescription: Does PDFs. Use for PDFs.\n---\nbody")
    assert data == {"name": "pdf-tools", "description": "Does PDFs. Use for PDFs."}
    assert not diags
    assert not validate_frontmatter(data, "pdf-tools")


def test_body_offset_points_at_body():
    text = "---\nname: a\ndescription: b\n---\nHELLO"
    _, off, _ = split_frontmatter(text)
    assert text[off:] == "HELLO"


def test_missing_fence_and_unclosed():
    assert "SF101" in codes(fm("name: x\n")[1])
    assert "SF102" in codes(fm("---\nname: x\n")[1])


def test_bom_is_tolerated():
    data, diags = fm("﻿---\nname: a\ndescription: b\n---\n")
    assert data and not diags


def test_invalid_yaml_and_non_mapping():
    assert "SF105" in codes(fm("---\ndescription: a: b: c\n  - x\n---\n")[1])
    assert "SF106" in codes(fm("---\n- a\n- b\n---\n")[1])


def test_yaml_anchors_rejected():
    text = "---\nname: a\ndescription: &d hello\nlicense: *d\n---\n"
    assert "SF104" in codes(fm(text)[1])


def test_name_rules():
    bad = {"PDF-Tools": "SF113", "-pdf": "SF113", "pdf-": "SF113", "pdf--x": "SF113", "a" * 65: "SF112"}
    for name, code in bad.items():
        assert code in codes(validate_frontmatter({"name": name, "description": "d"}, name)), name
    assert "SF114" in codes(validate_frontmatter({"name": "abc", "description": "d"}, "other"))
    assert "SF110" in codes(validate_frontmatter({"description": "d"}, None))


def test_description_rules():
    assert "SF115" in codes(validate_frontmatter({"name": "a"}, "a"))
    assert "SF116" in codes(validate_frontmatter({"name": "a", "description": "   "}, "a"))
    assert "SF117" in codes(validate_frontmatter({"name": "a", "description": "x" * 1025}, "a"))
    assert not validate_frontmatter({"name": "a", "description": "x" * 1024}, "a")


def test_optional_fields():
    assert "SF118" in codes(validate_frontmatter({"name": "a", "description": "d", "compatibility": "x" * 501}, "a"))
    assert "SF120" in codes(validate_frontmatter({"name": "a", "description": "d", "metadata": {"v": 1.0}}, "a"))
    assert "SF119" in codes(validate_frontmatter({"name": "a", "description": "d", "metadata": "x"}, "a"))


def test_portable_mode_rejects_claude_code_fields():
    data = {"name": "a", "description": "d", "argument-hint": "[x]"}
    assert "SF124" in codes(validate_frontmatter(data, "a"))
    assert "SF123" in codes(validate_frontmatter(data, "a", portable=True))
    assert "SF125" in codes(validate_frontmatter({"name": "a", "description": "d", "bogus": 1}, "a"))


def test_allowed_tools_parsing():
    assert parse_allowed_tools("Bash(git add *) Bash(git commit *) Read") == ["Bash(git add *)", "Bash(git commit *)", "Read"]
    assert parse_allowed_tools(["Read", "Write"]) == ["Read", "Write"]
    assert parse_allowed_tools(None) == []
    assert parse_allowed_tools("Read, Grep") == ["Read", "Grep"]
