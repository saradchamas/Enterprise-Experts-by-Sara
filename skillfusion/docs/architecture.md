# Architecture

```
            ┌──────────── discovery/ (read-only) ─────────────┐
 skill dirs │ roots → scan → frontmatter (safe_load, no       │ → SkillRecord (+trust, flags, sha256)
            │ aliases) → injection scan → dedupe → trust → cache│
            └─────────────────────────────────────────────────┘
                                   │
            manifests/  explicit > reviewed > extracted > inferred  → CapabilityManifest
                                   │
 task ──► matching/intent ──► compiler/planner ──► compiler/pipeline ──► SkillFusion IR
          (goals, tags,        (AND-OR search,      (IR build, structure checks,
           scores)              adapters, reuse)     dead-node removal, security/analyzer,
                                                     approval nodes, acceptance, schema)
                                   │
                       runtime/orchestrator  ── deterministic: input, adapter, builtin:*
                                   │         └─ delegated: claude → handoff.json / handoff.md
                       runtime/artifacts (content-addressed, provenance chains)
                                   │
                       validation/checks  → passed / failed / not_run
                                   │
                       generation/composite  → Agent Skills package (reference-only)
```

## Key design decisions

* **Types drive composition.** The planner chains skills backwards from goal artifact types. It
  minimises cost, where cost = skill cost (trust- and provenance-adjusted) + adapter cost + inputs.
  Missing leaves cost 100, so they surface as diagnostics instead of being invented.
* **Adapters bridge; they do not replace capabilities.** Goals must come from a skill or from user
  input. Adapters only connect a producer to a consumer.
* **Shared steps are reused.** After a first pass, skills already in the plan cost almost nothing, so
  several goals share intermediate steps (the slides reuse the report).
* **Inferred contracts lose ties.** A plan that relies on a skill whose contract was only inferred pays
  a penalty of 10 × (1 − confidence).
* **Security-relevant node fields are never trusted from a file.** `execute` and `validate` re-derive
  the executor, permissions, sensitivity, params and ports from the installed skill (SF326), and
  rebuild approval nodes from policy.
* **Planning is polynomial.** The AND-OR search is memoised per (type, port, final). Cycles are cut
  by marking in-progress types unavailable, and results computed under that assumption are not
  memoised. Producers are indexed by output type and pruned by branch-and-bound.

## Execution model

1. **Deterministic** (CLI-native): `input`, `adapter` and `builtin:*` skill nodes run in a thread pool,
   level by level as their dependencies finish. Each step gets its own sandbox directory under the
   run folder.
2. **Claude-guided**: `claude` nodes stop the run with status `delegated`. `handoff.md` and
   `handoff.json` list the input artifact paths, the expected output types and their JSON Schemas.
   Claude produces the outputs and the run resumes with `--resume <run> --provide node.port=file`.
   Provided outputs are schema-validated and marked `provided`.

Checkpoints (`state.json`) are written after every node. Resume refuses a checkpoint from a different
workflow (fingerprint mismatch) and recomputes any artifact whose hash no longer matches.

## Run directory

```
.skillfusion/runs/<run-id>/
  workflow.sfir.json   the exact IR that ran
  state.json           checkpoint (node states, artifact refs + sha256)
  trace.jsonl          structured, redacted event log
  summary.json         final result + validation
  handoff.json/.md     only when delegated
  artifacts/           content-addressed outputs
  sandbox/<node>/      per-step scratch space (e.g. patched code copies)
```
