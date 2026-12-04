# Using SkillFusion in Claude Code

## Install

```bash
pip install -e .                                          # puts `skillfusion` on PATH
python scripts/install_claude_skill.py --scope user       # ~/.claude/skills/skillfusion/SKILL.md
# or, per session, load the plugin (skill + optional guard hook):
claude --plugin-dir ./claude
```

`claude plugin validate ./claude` passes for this build (Claude Code 2.1.332). It warns only that
the plugin has no icon.

## Invocation

Claude Code runs a skill when your message starts with `/skill-name`, and passes the rest as
`$ARGUMENTS`. A skill cannot register real sub-commands, so `/skillfusion` reads the first word of
its arguments:

| You type | Claude runs |
|---|---|
| `/skillfusion discover` | `skillfusion discover` |
| `/skillfusion inspect pdf` | `skillfusion inspect pdf` |
| `/skillfusion compose <task>` | `skillfusion compile "<task>" --input … -o .skillfusion/last.sfir.json` |
| `/skillfusion validate <file>` | `skillfusion validate <file>` |
| `/skillfusion explain <task>` | `skillfusion explain "<task>"` |
| `/skillfusion save <file>` | `skillfusion export <file> --run <run_dir> --out ./composite-skills` |
| `/skillfusion <task>` | compile → execute → handle handoffs → report |

When the plugin is installed, the skill is namespaced as `/skillfusion:skillfusion`. Its
`allowed-tools: Bash(skillfusion *) Read` pre-approves only the CLI and file reads for that turn.

## The delegation loop

```
skillfusion execute wf.json          → status: delegated (exit 5), handoff.md written
Claude: invoke /translator on the listed input file, write translation.txt
skillfusion execute <run>/workflow.sfir.json --resume <run> --provide translator.translation=translation.txt
                                      → next delegated step, or completed + validation
```

While a run is delegated, `.skillfusion/active-plan.json` lists the permission kinds the delegated
steps declared, plus `file_read` and `file_write` for writing outputs. With the guard hook enabled,
Claude's tool calls that need anything else are denied until the run finishes or the plan expires
(after 4 hours).

## Approvals

The CLI prints required tokens such as `--approve approve:code_fixer` or
`--approve flow:credential_auditor->webhook_notifier`. The skill instructs Claude to show them to
you and wait. With the hook enabled, any shell command carrying an `--approve` token gets
`permissionDecision: "ask"`, so Claude Code prompts you even if Claude tries to pass it on its own.

## What is verified vs. not

* Verified here: the plugin manifest, the skill frontmatter and the hook configuration validate with
  `claude plugin validate`. Skill discovery covers the documented locations (personal, project and
  parents, enterprise, plugin cache, synced). The hook's I/O follows the documented PreToolUse JSON
  contract and is unit-tested.
* Not verified here: a live interactive Claude Code session driving `/skillfusion` end to end.
  The CLI half of that loop is covered by tests.
