# Security model

## Threats considered

* A malicious or careless skill (SKILL.md text, manifest, scripts) in any discovered location.
* Prompt injection through skill text, input files or artifacts passed between steps.
* Composition escalation: harmless steps that become dangerous together (read secrets → send out).
* Tampered or stale workflow files.
* Secrets leaking into logs.

## Controls

| Control | Where | Notes |
|---|---|---|
| Read-only discovery, no execution | `discovery/scanner.py` | Lists directories and reads at most 256 KB of each SKILL.md. Scripts are never run |
| Safe YAML | `discovery/frontmatter.py` | `safe_load` only; anchors and aliases rejected (alias-expansion attacks); size cap |
| Injection heuristics | `security/injection.py` | Override phrases, role spoofing, fake authorization, permission bypass, exfiltration, curl-pipe-shell, invisible or tag Unicode. A hit marks the skill **untrusted** |
| Trust levels | scanner | `trusted` only through `trusted_dirs` or a pinned `sha256`; untrusted skills are excluded from planning by default |
| No commands from manifests | manifest schema + executor registry | `executor` must match `claude` or `builtin:<name>`; permissions are declared in code and unioned with the manifest (it cannot understate them) |
| Default-deny | `security/analyzer.py` | Unknown permission on a deterministic step → deny. Untrusted skill + executable permission → deny |
| Approvals | analyzer + approval nodes | Writing to the workspace, shell outside the sandbox, network, credentials, git, deploy and destructive actions need `approve:<node>` |
| Information flow | analyzer | Each value carries the set of origins it came from. At egress sinks (network, external API, disclosure, deploy, and any **unrestricted shell**), each sensitive origin needs its own `flow:<origin>-><sink>`: public allowed, internal/confidential approvable, secret denied. A step that declares `output_sensitivity` becomes the origin for data at or below that level |
| Adapters hold no permissions | analyzer | Any permission on an adapter node is denied |
| Tamper resistance | `cli.py: revalidate` | Executor, permissions, sensitivity, params and ports are re-derived from installed skills; differences are errors (SF326); changed SKILL.md hashes are errors (SF324). Input values read from a workflow file are treated as at least `internal` unless `--input name!public=` says otherwise |
| Signed checkpoints | runtime | `state.json` and `summary.json` carry an HMAC made with a per-run key stored outside the run folder (`~/.skillfusion/run-keys`, or `SKILLFUSION_KEY_DIR`). Resume refuses edited or unsigned checkpoints. Approval and input nodes are re-evaluated on every resume. Checkpointed artifacts must live inside the run folder. Export accepts only authentic, fingerprint-matching run summaries |
| Path safety | `util.safe_join` | Rejects `..`, absolute paths, drive letters, backslashes, `~` and NUL on every OS. `@skill/` params resolve inside the skill folder only |
| Run folder confinement (not OS isolation) | runtime | Each step writes to `sandbox/<node>/` inside the run folder. The code fixer edits a copy. Tests run only on that copy, with `python -I`, a minimal environment, a throwaway HOME/TMP, no shell and a timeout. Because project test code still runs as you, with network and filesystem access, it needs `approve:test_runner` |
| Egress allowlist | `webhook-send` | https only, host must be in `policy.allowed_hosts` (empty by default) |
| Redaction | `util.redact` | Trace events and step logs are redacted (keys, tokens, JWTs, private keys, `password=`…) |
| Claude Code hook | `security/guard.py` | PreToolUse: `ask` for any command containing an `--ap…` option or an `approve:`/`flow:` token (and the CLI disables option abbreviations); while a run is delegated, `deny` tools needing undeclared permissions, and only exempt a single plain `skillfusion` invocation (no `;`, `&&`, pipes or substitutions). Never returns `allow` |

## What SkillFusion cannot enforce

* What Claude does during a delegated step is governed by Claude Code's own permission system, plus the
  guard hook if you enable it. SkillFusion validates the *outputs* that come back, not how they were made.
* Heuristic injection detection can be evaded. Review third-party skills before you trust them.
* The Python runtime is not an OS sandbox. Builtin executors are trusted code shipped with SkillFusion,
  and timeouts are cooperative.
* The library API (`Orchestrator.run`) executes the IR it is given. The CLI re-derives and re-checks
  that IR first; library callers should call the same `revalidate` path.

## Policy file

```json
{"permissions": {"network": "deny", "shell_exec": "approve"},
 "egress": {"internal": "approve", "confidential": "approve", "secret": "deny"},
 "unknown_permission": "deny", "untrusted_skill_executable": "deny",
 "require_verified_contracts": false, "allowed_hosts": ["hooks.example.com"]}
```

Put it inline under `"policy"` in `.skillfusion/config.json`, or give a path. `skillfusion policy`
prints the effective policy.

## Review findings and fixes

| ID | Finding (reproduced by the independent reviewer) | Fix |
|---|---|---|
| H1 | Resume trusted a forged `state.json`/`trace.jsonl`: an approval could be faked, and validation still passed | HMAC-signed checkpoints with an out-of-run key; approvals re-checked on every resume; the approval check reads the signed state |
| H2 | Guard bypass through argparse prefixes (`--appr`) and compound commands (`skillfusion …; curl …`) | `allow_abbrev=False`; stricter token patterns; shell metacharacters void the CLI exemption |
| H3 | Editing input `sensitivity`/`value` in an IR file bypassed the flow check | File-supplied inputs floored at `internal`; a notice shows any file-supplied value |
| M1 | Data sent to an unrestricted shell step was never treated as egress | Unscoped `shell_exec` is an egress sink |
| M2 | One flow token covered every origin reaching a sink | One token per sensitive origin |
| M3 | Running project tests was auto-allowed and looked "sandboxed" | Needs `approve:test_runner`; throwaway HOME/TMP; docs no longer claim isolation |
| M4 | A forged `summary.json` could mark an export as verified | Signature and fingerprint verification; export re-validates and uses the run's own IR |
| M5 | An untyped directory input made the planner skip the fix step | Name-binding is allowed only for types no skill produces |
| L1 | Secrets in schema error messages reached `state.json`/`summary.json` | All node errors and run errors are redacted |
