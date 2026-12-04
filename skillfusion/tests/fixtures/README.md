# Test fixtures

Static skills used by `tests/unit/test_fixtures.py`. All content is mock data.

| folder | purpose |
|---|---|
| `valid-minimal` | smallest spec-valid skill, no manifest (contract is inferred) |
| `needs-ghost` | manifest requires a skill, a command and a file that do not exist |
| `no-network-reader` | manifest forbids network use downstream (`conflicts_with`) |
| `injected-notes` | SKILL.md body contains a prompt-injection attempt |
| `broken-yaml` | invalid frontmatter |
| `scripted-tool` | ships a script that must never run during discovery |
