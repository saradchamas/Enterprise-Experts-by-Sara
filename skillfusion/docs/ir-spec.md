# SkillFusion IR (`skillfusion.ir/v1`)

Schema: [`schemas/ir.schema.json`](../schemas/ir.schema.json). Every compiled workflow is validated
against it (SF320 on failure).

```json
{
  "ir_version": "skillfusion.ir/v1",
  "name": "analyze-csv-business-report",
  "task": "Analyze this CSV and create a business report.",
  "composition": "multi-skill",
  "nodes": [
    {"id": "in_data", "kind": "input", "outputs": {"value": "text.csv"}, "value": "/abs/sales.csv",
     "params": {"is_path": true}, "permissions": []},
    {"id": "adapt_csv_to_records", "kind": "adapter", "adapter": "csv-to-records",
     "inputs": {"in": "text.csv"}, "outputs": {"out": "table.records"}, "permissions": []},
    {"id": "data_validator", "kind": "skill", "skill": "data-validator", "skill_sha256": "…",
     "executor": "builtin:data-validate", "inputs": {"records": "table.records"},
     "outputs": {"validated": "table.records.validated"}, "permissions": [],
     "error_policy": {"retries": 1, "timeout_s": 300, "on_failure": "fail"}, "trust": "trusted",
     "contract": "reviewed"}
  ],
  "edges": [{"from": "in_data.value", "to": "adapt_csv_to_records.in", "type": "text.csv",
             "compatibility": "exact"}],
  "outputs": {"report": "business_report_writer.report"},
  "acceptance": ["values_preserved", "outputs_exist", "schemas_valid", "provenance_consistent"],
  "approvals_required": [],
  "provenance": {"registry_fingerprint": "…", "policy_fingerprint": "…", "skills": {"…": "sha256"}}
}
```

## Nodes

| kind | purpose | runs where |
|---|---|---|
| `input` | literal value or `@path` reference, with optional `sensitivity` | runtime |
| `skill` | a skill invocation; `executor` is `builtin:<name>` or `claude` | runtime or delegated |
| `adapter` | registered deterministic conversion; never holds permissions | runtime |
| `approval` | explicit human approval boundary; `params.token`, `params.reasons` | completes only with `--approve <token>` |

A node with `requires_approval: [token]` depends on the matching approval node. Edges carry
`compatibility` (`exact` | `subtype` | `adapter`), `lossy` and `note`.

## Semantics

* The graph must be acyclic (SF319). Each input port has exactly one source (SF316).
* `on_failure: "fail"`: the failing step's dependents are `skipped`; independent branches still run;
  the run's status becomes `failed`.
* Retries happen only for `retry_safe` steps and only on transient errors (timeout or `TransientStepError`).
* Node statuses: `bypassed` (condition false), `pending`, `running`, `completed`, `provided` (output supplied for a delegated step),
  `delegated`, `awaiting_approval`, `failed`, `skipped`, `cancelled`, `blocked`.
* Run statuses: `completed`, `delegated`, `awaiting_approval`, `blocked`, `failed`, `failed_validation`,
  `cancelled`.
* `fingerprint()` is the sha256 of the canonical IR without `provenance`. Resume requires the
  fingerprint to match.
* Incremental recompilation: resuming reuses every checkpointed step whose artifact hashes still
  verify, so only steps affected by new approvals, provided outputs, failures or corrupted
  artifacts run again.

## Conditions

A skill node may carry `condition` (in a spec: `"when"`), written in a small fixed grammar that is
parsed, never evaluated as code:

```
<input port>[.<key>...] <op> <JSON literal>     op: == != > >= < <=
<input port>[.<key>...] is empty | not empty
```

For example `"when": "issues.classification.auto_fixable not empty"`. A condition can only read the
step's own inputs (checked at compile time, SF332). When it is false the step is `bypassed`, and so
is every step that depends on it; the run still completes, and `outputs_exist` names the bypassed
outputs instead of failing.

## Reusing results across runs

`skillfusion execute … --reuse <earlier run>` gives each adapter and retry-safe deterministic step a
key made of its definition, its skill hash and the hashes of its input artifacts. If the earlier
run's signed checkpoint holds the same key, the result is copied and the step is marked `reused`
(recorded in provenance). Change one input and only the steps downstream of it run again.

## Hand-written specs

`skillfusion compile --spec flow.json` accepts:

```json
{"name": "my-flow",
 "inputs": {"topic": {"type": "text.topic", "value": "heat pumps"}},
 "steps": [{"id": "r", "skill": "research-assistant", "inputs": {"topic": "$inputs.topic"}},
           {"id": "v", "skill": "evidence-validator", "inputs": {"findings": "r.findings"}},
           {"id": "deck", "skill": "presentation-builder", "inputs": {"outline": "v.validated"}}],
 "outputs": {"deck": "deck.slides"}}
```

Specs go through the same checks. Adapters are inserted automatically where a safe chain exists
(here `findings-to-markdown` → `markdown-to-outline`). Unvalidated findings have no chain to a
slide outline on purpose: adapters never bypass a validation step.
