# Skill Capability Manifest (`skillfusion.capability/v1`)

Standard SKILL.md files describe skills in prose; they contain **no** machine-readable
input/output contract. SkillFusion keeps contracts in an optional `skillfusion.manifest.json`
next to SKILL.md. Schema: [`schemas/capability-manifest.schema.json`](../schemas/capability-manifest.schema.json).

```json
{
  "manifest_version": "skillfusion.capability/v1",
  "skill": "report-writer",
  "contract_version": "1.0.0",
  "tasks": ["document"],
  "keywords": ["report", "structured"],
  "inputs":  [{"name": "findings", "type": "research.findings.validated"}],
  "outputs": [{"name": "report", "type": "document.markdown"}],
  "permissions": [],
  "executor": "builtin:doc-from-findings",
  "output_sensitivity": null,
  "retry_safe": true,
  "acceptance": ["citations_preserved"],
  "provenance": {"method": "reviewed", "confidence": 1.0, "verified": true, "evidence": ["..."]}
}
```

## Fields

* `inputs` / `outputs`: ports with `name` (snake_case), `type` (an artifact type, optionally `@major`),
  `required` (default true) and `sensitivity`.
* `permissions`: `kind` or `kind:scope`. Kinds: `file_read`, `file_write`, `shell_exec`, `network`,
  `external_api`, `credentials`, `data_disclosure`, `destructive`, `git`, `deploy`, `untrusted_code`, `model`.
  Scopes include `sandbox` and `workspace`.
* `executor`: `claude` (delegated) or `builtin:<registered name>`. Nothing else is accepted.
* `params`: static parameters. `"@skill/<relative path>"` resolves inside the skill folder only.
* `requires`: dependencies and environment. `skills` (must be installed, SF327), `optional_skills`
  (reported if absent), `commands` (must be on PATH, SF328), `files` (must exist in the skill folder,
  SF330), `os` and `python` (SF329). Nothing is executed to check these.
* `resources`: `disk_mb` (checked against free space, SF331), `memory_mb` and `network` (declarative).
* `conflicts_with`: permission kinds that must not appear in any step downstream of this skill
  (SF406). Use it for skills whose output must never reach, say, a network step.
* `acceptance`: named post-run checks (see `validation/checks.py`).
* `provenance.method`: `explicit` | `reviewed` | `extracted` | `inferred`. `verified: true` is honoured
  only for trusted skills.

## Artifact types

`skillfusion types` lists the lattice. JSON types carry JSON Schemas (for example `research.findings`
requires `topic`, `findings[{claim, source_ids}]` and `sources[{id, title}]`). A producer of type P can
feed a consumer port of type C when P is C or a subtype of C, when an adapter chain exists, or when a
user input of a broader type is bound by name (reported as SF205).

## Versioning rules

* `name@N` refers to major version N. Unversioned references match any version.
* Different majors are incompatible (SF208). Minor changes must be additive (new optional fields only).
* `contract_version` follows semver and changes with the ports.

## How contracts are obtained

1. Explicit manifest (validated against the schema; must name the same skill).
2. Deterministic extraction: `allowed-tools` → permissions (`Bash(git *)` → `shell_exec` + `git`,
   `WebFetch` → `network`, `mcp__*` → `external_api`), `!` dynamic injection → `shell_exec`,
   `scripts/` → `untrusted_code` (unless trusted).
3. Heuristic inference from the description → `inferred`, confidence 0.25–0.4, with evidence.
4. Optional model-assisted drafting: `skillfusion infer-prompt <skill>` prints a prompt for Claude. The
   result must be reviewed by a person and saved as an explicit manifest.

Tool-implied permissions are always added to explicit manifests (SF144), so a manifest can never
claim fewer permissions than its `allowed-tools` imply.
