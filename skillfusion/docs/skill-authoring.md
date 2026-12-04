# Making your skills composable

Any valid Agent Skill works with SkillFusion. Adding a manifest makes it work *well*.

1. Keep SKILL.md valid: `skillfusion lint path/to/skill` (add `--portable` for claude.ai or Skills API
   uploads, which reject Claude Code-only fields). Quote descriptions that contain `: `. Unquoted, YAML
   parses them as a mapping and the skill is marked untrusted (SF105).
2. Add `skillfusion.manifest.json` next to SKILL.md ([contract spec](contract-spec.md)). Start from the
   draft: `skillfusion inspect my-skill --emit-manifest > my-skill/skillfusion.manifest.json`, then
   correct the ports and permissions by hand and set `provenance.method` to `reviewed`.
3. Choose the most specific artifact types (`skillfusion types`). Prefer producing validated subtypes
   (for example `research.findings.validated`) from validation steps. Downstream skills that require
   them then pull the validator into the plan automatically.
4. Declare permissions honestly. `allowed-tools` adds to them anyway, and builtin executors add their own.
5. Mark `output_sensitivity` (`confidential`, `secret`) when your outputs carry sensitive data. That is
   what enables information-flow protection downstream.
6. Use `executor: "claude"` unless SkillFusion ships a deterministic executor for the step. Manifests
   can never contain commands.
7. Trust your own skills explicitly in `.skillfusion/config.json`, either by folder (`trusted_dirs`)
   or pinned by hash (`trusted_skills: {"name": "<sha256 of SKILL.md>"}`).

## Generated composite skills

`skillfusion export` writes:

```
research-to-presentation/
  SKILL.md                    spec-valid frontmatter (validated in portable mode), how to run, permissions
  workflow.sfir.json          the IR with input values removed
  skillfusion.manifest.json   composite contract: inputs, outputs, union of permissions
  references/DEPENDENCIES.md  dependency skills by name + SKILL.md sha256 (not copied)
```

Export requires a run that completed with validation passed. Otherwise use `--allow-unverified`,
and the skill is marked `experimental`. Export refuses to write into `.claude/skills` folders
without `--install` and never overwrites without `--force`.
