# Recommendations and the Verified Improvement Loop

<!-- Generated from the full skill by the Lite build tool. Edit the source there, then rebuild. -->

A review is useful when it answers four questions with evidence: what is wrong, what is the best solution *for this project*, did the improvement actually work, and is the project ready to release. This file covers the middle two.

## What a recommendation must contain

Every High or Critical finding, and every change you propose to make, is written up with:

| Field | Content |
|---|---|
| Problem | What is wrong and what it costs, with the evidence ID. |
| Affected files | Paths and lines. |
| Source | An authoritative reference for the fix: the framework's or vendor's own documentation, or a recognised standard (OWASP ASVS, NIST SSDF, WCAG, the language's style guide). Give the address and, where available, the version or publication date it applies to. Look it up; do not cite from memory, and never invent an address. If you could not find a source, say "no authoritative source found" and mark the recommendation as your own judgment. |
| Applicability | Why it fits this project: the versions actually in use (from the manifest or lockfile), the stack, the scale and risk profile from the intake. |
| Options | The recommended change and at least one alternative, including "do nothing" when that is defensible. |
| Trade-offs | Effect on security, performance, maintainability and cost. |
| Approval needed | What the user must approve (files, commands, external systems). |
| Verification | The exact check that will show it worked, and the acceptance criterion agreed beforehand. |

Do not apply a best practice because it is a best practice. Recommend what a demonstrated problem or a stated risk calls for. A weekend prototype does not need a service mesh; say so rather than padding the report.

Check compatibility before recommending: a fix written for a newer major version of a framework than the project uses is not a fix.

## The loop

1. **Baseline.** Establish a reproducible measurement before touching anything: the failing test, the vulnerable request, the benchmark. For a problem found by reading, write a probe that demonstrates it (see `references/project-types.md`, "Reviewer-written checks") and keep it in `probes/` in the review folder, outside the project, so the identical script runs before and after. Agree the acceptance criterion now and write it into the evidence log with the baseline, before anything is changed: the metric, the smallest change that counts, and the largest regression allowed elsewhere. Do not change these thresholds once the candidate has been measured.
2. **Identify** the cause and record the evidence.
3. **Research** compatible solutions (see Source above).
4. **Propose** the smallest change that solves it. Small changes can be reviewed, measured and reverted.
5. **Approval.** The user decides. Record it in `approvals.md`: who approved, when, which findings, and which files the change may touch.
6. **Implement** on a branch or worktree.
7. **Re-run the same check**, the same way, on the same machine: the same benchmark, the same test command, the same request.
8. **Compare.** Run each side at least five times and write down every result. Call a change an improvement only when the difference is larger than the run-to-run noise (twice the standard deviation of the baseline runs) and meets the agreed threshold. If runs failed, or the command, metric or environment differed, there is no comparison: say so.
9. **Check for regressions**: the full test suite, and a second look at security and cost.
10. **Keep or revert.** Keep the change only if the acceptance criterion passed. Otherwise revert it, or leave the finding open and report the change as unproven. Never describe an unmeasured change as an improvement.

### When the goal is not speed

For a performance change the criterion is "improved". For a correctness or security fix, performance is a guard, not the goal: the fix is expected to cost something. Agree beforehand how much slower is acceptable, in absolute terms that matter to the project as well as in percent (a function that takes 35 nanoseconds can double without anyone noticing).

If the fix is proven correct and the guard fails, that is a decision for the user, not a failure to hide: set the finding to `pending_decision` with a `note` giving the numbers and the choice (keep, revert, or rework). It stays unresolved for the scorecard until they decide.

### Scope of an approval

- An approval covers the paths it names. Documentation, changelog and diagrams that the change makes stale are part of the change: ask for them to be included in the approval, or list them as follow-up.
- If the approved work makes another finding untrue as a by-product (new tests end "no test loads the code"), you may mark that finding `fixed` with its own verification run, and say in the change log that it was a by-product.
- Do not widen a fix beyond what was approved (renaming an interface, adding validation nobody asked for). If the fix needs it, say so and ask.
- One commit per approved fix. When two fixes touch the same file, check that each can be reverted alone, and say so if it cannot.
- Evidence records the commit and whether there were uncommitted changes. Re-run the verifying checks after committing, so the evidence describes the commit you are handing over.
- After remediation the scorecard describes the fix branch, not the default branch. Say which commit each scorecard refers to; copy `scorecard.md` to `scorecard-before-remediation.md` before the first change.

### Benchmarks that mean something

- Same command, same data, same machine, nothing else heavy running. Discard the first runs so caches and JITs settle.
- At least 5 measured runs when a run is short. Report the spread, not just one number.
- For a service, measure what users feel: record p95 latency or throughput from a load tool's output rather than timing the tool itself.
- Load tests run against local or staging targets the user allowed. Never production.
- A laptop benchmark shows direction, not production numbers. Say so in the report.

## Independent review

The author of a change is the worst person to judge it. Each approved change is reviewed by someone who did not write it: the `independent-reviewer` reviewer when available, otherwise you, re-reading the diff cold. The reviewer checks:

- Does the diff do what the approved recommendation said, and only that? Any file outside the approved paths?
- Does the re-check actually exercise the fix, or would it pass without it?
- New risks: security (input handling, auth, secrets), data (migrations, loss), behaviour changes callers depend on, cost.
- Are tests added or updated for the changed behaviour? Was any test weakened or deleted to make it pass?
- Is the rollback path real?

The reviewer's verdict (`approve`, `changes needed`, with reasons) goes into `change-log.md`. A change the reviewer rejects is not marked `fixed`.

## change-log.md

One entry per change: finding IDs, owner expert, approval (who, when), branch, files, what changed, baseline and candidate evidence IDs, benchmark verdict if any, reviewer verdict, rollback instruction.
