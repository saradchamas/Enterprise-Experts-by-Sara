# Competitive analysis and differentiation

Reviewed on 2026-11-27 against public repositories and registry listings. SkillFusion is **not**
the first attempt at skill composition. This page says what already exists and where SkillFusion
adds something concrete.

## Existing approaches

| Project | Approach | What it does well | What it does not do |
|---|---|---|---|
| Dev869/skill-orchestrator | Meta-skill (SKILL.md + scan script) | Scans project, personal, plugin-cache and claude.ai skill folders while reading only the first 8 KB of each SKILL.md; decomposes multi-domain tasks; skips orchestration for trivial tasks | No typed I/O contracts, no permission or data-flow analysis, no runtime: the model sequences skills from prose |
| notque/claude-code-toolkit `skill-composer` | Meta-skill describing "validated execution DAGs" | Prefers short 2–3 skill chains and avoids unrequested additions | The DAG and its "validation" live in the model's reasoning; nothing checks types or permissions mechanically |
| fernandezbaptiste/Skrillz `workflow-skill-creator` (also mirrored in community registries) | Guided authoring of workflow skills | A systematic 5-step composition process; considers dependencies and integration points | Produces prose workflows; inputs and outputs are described, not enforced |
| onewave-ai `skill-composer-studio` | Meta-skill for chaining skills with handoffs | Conditional logic and output→input handoffs, presented as diagrams | Handoffs are unchecked; no security model |
| kdoronin `skill-orchestrator` | Planning meta-skill for programming tasks | Maps steps to skills (testing, security, performance) | Programming-only; plan only |
| oaustegard `orchestrating-skills` | Python script with a skill library | Code-level orchestration of a fixed skill library | Fixed library, not discovery-driven; no contracts or policy |

The Claude Code platform already provides building blocks that SkillFusion uses rather than
replaces: skill discovery locations and precedence, `$ARGUMENTS`, `context: fork` subagents,
`allowed-tools` pre-approval, and PreToolUse hooks that can `deny`/`ask`.

## Where SkillFusion is different

1. **Contracts are data, and they record where they came from.** Every skill gets a versioned capability
   manifest whose provenance is `explicit`, `reviewed`, `extracted` or `inferred`. Inferred contracts carry
   a confidence score and evidence, are never marked verified, and lose to verified plans in planning.
2. **A compiler, not a prompt.** Tasks compile to a JSON-Schema-validated IR. Cycles, type mismatches,
   version conflicts, missing inputs and tools, ambiguous mappings and unregistered executors are
   reported as stable diagnostic codes with hints.
3. **Whole-workflow security.** Permissions are checked per node and across the graph. Sensitivity labels
   propagate along edges, so a "read confidential file → post to webhook" pair is blocked even though each
   skill looks harmless on its own. Approvals are explicit tokens; history never changes policy.
4. **Honest execution.** Deterministic steps really run, with checkpoints, retries, timeouts and resume.
   Model steps are delegated through a handoff and marked `provided` when their outputs come back,
   never simulated as `completed`.
5. **Verification that can say "not run".** Acceptance checks report `passed`, `failed` or `not_run`.
6. **Reusable, reference-only composites.** Exports are spec-valid Agent Skills packages that pin
   dependencies by hash instead of copying them, and they refuse to install into Claude skill folders
   unless you ask them to.

## Where others are ahead

* Prompt-only orchestrators work immediately with any skill. SkillFusion only gets its full value when
  skills have manifests; without one it falls back to low-confidence inference.
* Model-driven decomposition handles open-ended requests that a deterministic lexicon misses.
  SkillFusion expects Claude to supply `--goal` in those cases.
