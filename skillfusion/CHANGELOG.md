# Changelog

## 0.1.0 - 2026-11-27

First release.

* Read-only, cached, cross-platform discovery for personal, project (plus parents), enterprise, plugin,
  synced and configured skill locations. Detects duplicates (with precedence), symlinks and loops,
  invalid metadata, oversized and non-UTF-8 files, and injection markers. Trust levels.
* Agent Skills frontmatter validation (`skillfusion lint`, including `--portable` mode).
* Skill Capability Manifest v1 (explicit, reviewed, extracted, inferred), with confidence and evidence.
* Artifact type lattice with JSON Schemas and major-version compatibility.
* Deterministic task analysis and skill scoring.
* Planner: AND-OR search with adapter bridging, shared-step reuse, a preference for verified
  contracts, branch-and-bound and cycle-safe memoisation.
* SkillFusion IR v1 + JSON Schema; structural diagnostics SF3xx.
* Permission and information-flow analysis, approval tokens, PreToolUse guard hook.
* Runtime: parallel scheduling, timeouts, bounded retries, cancellation, checkpoints and resume,
  Claude handoff and `--provide`, redacted traces.
* Validation checks with passed / failed / not_run.
* Composite skill export (reference-only, verified-run gated).
* Opt-in local SQLite history.
* 19 example skills, 5 demonstration workflows, benchmarks, Claude Code plugin.
* Security hardening from an independent review (H1-H3, M1-M5, L1): signed checkpoints, per-origin flow tokens, shell egress, guard fixes, verified exports.

## 0.2.0 - 2026-12-04

Closes the remaining gaps against the original brief.

* Manifests: `requires` (skills, optional skills, commands, files, OS, Python), `resources` and
  `conflicts_with`; compiler checks SF327-SF331 and SF406. Tool availability (SF308) is now also checked
  at compile time, not only on validate.
* Conditional steps (`when` / `condition`) with a parsed, non-executable grammar; `bypassed` status.
* `execute --reuse <run>`: reuse results of unchanged deterministic steps from a signed earlier run.
* Local history: fixed a bug where recorded names never matched ranked skills, so boosts were never
  applied; added per-step statistics used for adapter cost, start order, retries and cost estimates;
  `history stats`.
* `intent-prompt` for optional model-assisted goal selection.
* Static test fixtures in `tests/fixtures/`; 161 tests.
