# Benchmarks

Measured on Linux-6.18.44-fc-v880-x86_64-with-glibc2.39, Python 3.13.18. Reproduce with `python benchmarks/run_benchmarks.py`;
raw numbers are in `benchmarks/results.json`. Noise skills are synthetic SKILL.md files with random
descriptions and no manifests (so their contracts are inferred). Single machine, no repetition across
machines: treat these as indicative.

## Discovery

| skills | cold (ms) | warm cache (ms) |
|---|---|---|
| 50 | 37.6 | 8.8 |
| 200 | 111.5 | 25.3 |
| 1000 | 445.3 | 109.7 |

## Compilation and selection quality

Baseline: select every skill whose description shares a keyword with the task (typical of prompt-only
selection). Expected sets are the hand-specified minimal skill sets for the five demonstrations.

| installed skills | compile ms (median per task) | exact expected set | SkillFusion unnecessary rate | baseline unnecessary rate | baseline missed skills | peak traced memory (MB) |
|---|---|---|---|---|---|---|
| 19 | 65.01, 34.68, 37.12, 27.18, 14.84 | 5/5 | 0.0 | 0.433 | 1 | 2.9 |
| 219 | 64.05, 114.26, 69.69, 64.56, 52.31 | 5/5 | 0.0 | 0.978 | 1 | 1.9 |
| 1019 | 212.85, 293.8, 263.25, 286.5, 237.65 | 5/5 | 0.0 | 0.995 | 1 | 8.6 |

## Compatibility checks

20 hand-labelled (producer, consumer) type pairs, including version conflicts and
adapter-reachable pairs: accuracy 1.0 (mismatches: none). The labels were written by the
authors, so this is a regression check, not an independent evaluation.

## Fixture workflows

| workflow | expected | got | run ms |
|---|---|---|---|
| Research a topic, create a structured report, an | completed | completed | 23.1 |
| Analyze this CSV and create a business report. | completed | completed | 16.7 |
| Review my code, identify problems, fix approved  | completed | completed | 102.5 |
| Create content in English and Arabic, preserving | completed | completed | 14.1 |
| Audit my local credentials file and send the rep | blocked | blocked | 3.4 |

Success rate 100%. Example 4 uses mock outputs for its two Claude-delegated steps.

## History of a fix found by these benchmarks

The first benchmark run with 1,000 noise skills ran out of memory. The planner's memo was keyed by the
recursion stack, so the search grew combinatorially with the number of inferred producers. It was
rewritten as an AND-OR search memoised per (type, port) with cycle tainting, an output-type index and
branch-and-bound. That run also showed inferred noise skills displacing verified chains, which led to
the inferred-contract penalty. Both are covered by regression tests in `tests/unit/test_compiler.py`.

## Real installed skills (this machine)

Measured with the default locations on the build machine (user, synced and plugin-cache folders,
no SkillFusion config):

* 1,817 skills from 202 locations (1,787 plugin, 30 user). Cold discovery took 9.3 s while another
  process was competing for CPU. With a warm metadata cache, discovery plus manifest extraction took
  about 1.6 s (profiled); compiling one task took 0.23 s.
* 57 same-name shadowing warnings (SF138) and 30 skills reachable through two paths (SF130,
  de-duplicated).
* 85 skills (4.7%) were classified `untrusted`: one with invalid metadata and 84 matching an
  injection heuristic. Some flags are reasonable (install instructions that pipe `curl` into `bash`).
  Others are false positives, such as skills that *describe* prompt injection or approval policies.
  Untrusted skills are left out of planning by default, so expect to trust some of them explicitly
  after review.
* All 1,817 contracts were `inferred`, because none of the installed skills ship a manifest.
