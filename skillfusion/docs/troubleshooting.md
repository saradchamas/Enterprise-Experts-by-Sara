# Troubleshooting

| Symptom | Code | Fix |
|---|---|---|
| Skill shown as `untrusted` | SF105, injection flags | `skillfusion inspect <skill>` shows the reason. Quote descriptions containing `: `; review any flagged text |
| "could not determine what the task should produce" | SF301 | Pass `--goal <type>` (`skillfusion types`) |
| "no input or skill can provide X" | SF302 | Add `--input name:X=value` or `@path`; or install a skill that produces X |
| Untrusted skill excluded | SF303 | Review it, then trust it in config, or pass `--include-untrusted` (it still cannot run executable actions) |
| Ambiguous provider | SF306 | Two skills tie; pin one with a `--spec` workflow |
| Inferred contract warning | SF312 | Write or review a manifest; `require_verified_contracts` turns this into an error |
| Required skill, command or file missing | SF327, SF328, SF330 | Install the dependency, or pick another skill |
| Wrong OS or Python, or not enough disk | SF329, SF331 | Run where the skill is supported |
| Conflicting permissions | SF406 | A skill forbids that permission downstream; remove the step |
| Invalid condition | SF332 | Conditions may only read the step's own input ports; see docs/ir-spec.md |
| Type mismatch | SF207 | Add an adapter, change the step, or use a compatible skill |
| Blocked by information flow | SF412 | Check what data would leave, then `--approve flow:a->b`. SF410 (secret) cannot be approved |
| `awaiting_approval` | SF404 | Re-run with `--approve approve:<node>` (add `--resume <run>` to keep finished steps) |
| "skill changed since compile" | SF324 | Recompile, or review the change and pass `--allow-drift` |
| "differs from the installed skill" | SF326 | The IR file was edited or is stale; recompile |
| Resume refused (fingerprint) | — | You are resuming a different workflow; start a new run |
| Windows: `skillfusion` not found | — | Activate the venv (`.\.venv\Scripts\Activate.ps1`) or use `py -m skillfusion` |
| Arabic shows as `?` in PDF | — | The bundled PDF writer supports Latin-1 only (disclosed in the trace); use the HTML or Markdown output |

Exit codes: 0 ok · 1 diagnostics · 2 usage · 3 blocked/awaiting approval · 4 failed · 5 delegated · 130 cancelled.
