# SkillFusion

**Turn independent AI agent skills into typed, permission-checked, verifiable workflows.**

You describe the outcome you want. SkillFusion works out which installed skills can work together
to produce it, proves that their inputs and outputs fit, checks what the combined workflow is
allowed to do, runs the parts it can run itself, and hands the parts that need a model back to Claude
with exact instructions. Everything is recorded, so a run that works can be saved as a reusable skill.

```
$ skillfusion execute "Research a topic, create a structured report, and produce a presentation." \
      --input topic="heat pumps and the electricity grid"
run 20261127-103412-544b14: completed  (0.02s)
  research_assistant          completed   deterministic
  evidence_validator          completed   deterministic
  report_writer               completed   deterministic
  adapt_markdown_to_outline   completed   adapter
  presentation_builder        completed   deterministic
validation: PASSED
  [passed] citations_preserved: 2 source ids present in 2 documents
  [passed] provenance_consistent: hashes and producer chain consistent
```

SkillFusion is not the first skill orchestrator (see [docs/competitive-analysis.md](docs/competitive-analysis.md)).
Most existing ones are prompt-only meta-skills. SkillFusion adds a **compiler**: typed contracts, a
versioned workflow IR, whole-workflow permission and information-flow analysis, a deterministic
runtime with checkpoints, and validation that never reports a check that did not run as passed.

## What it does

| Stage | What happens | Module |
|---|---|---|
| Discover | Reads project, personal, enterprise, plugin, synced and configured skill folders. Read-only, never executes anything, caches metadata, detects duplicates, symlinks, invalid metadata and prompt-injection markers | `discovery/` |
| Understand | Builds a versioned **Skill Capability Manifest** per skill: explicit (`skillfusion.manifest.json`) > reviewed > extracted > *inferred*. Inferred contracts carry confidence and evidence and are never treated as verified | `manifests/` |
| Contracts | Artifact type lattice (`research.findings.validated` *is a* `research.findings`), JSON Schema per structured type, major-version compatibility | `contracts/` |
| Match | Deterministic task analysis (goals + capability tags) and skill scoring; no model or paid API required | `matching/` |
| Compile | Backward-chaining planner picks the smallest set of compatible skills, inserts adapters, builds **SkillFusion IR**, and checks cycles, types, missing inputs and tools, ambiguous mappings and unsupported steps | `compiler/` |
| Secure | Per-node permissions plus whole-graph **information-flow analysis** (confidential data reaching a network step is blocked until you approve that specific flow) | `security/` |
| Adapt | Deterministic, schema-validated converters (CSV→records, Markdown→slide outline…), with losses disclosed | `adapters/` |
| Run | Parallel, dependency-aware scheduler with timeouts, bounded retries, cancellation, checkpoints and resume. Claude-only steps are **delegated** through a handoff file, never simulated | `runtime/` |
| Validate | Contract checks before, during and after execution, plus named acceptance checks (citations kept, values kept exactly, RTL markup, tests passed, approval came before modification…) | `validation/` |
| Save | Exports a verified workflow as a spec-valid Agent Skills package that *references* its dependencies | `generation/` |
| Learn | Opt-in local SQLite history: nudges skill ranking (±0.2), makes adapters that failed cost more, starts slow steps first, gives retry-safe steps that needed retries one more, and feeds cost estimates. It never touches policy | `observability/` |

## Install

Requires Python 3.11+. Two runtime dependencies: PyYAML and jsonschema.

```bash
# macOS / Linux
python3 -m pip install --user "skillfusion @ git+https://github.com/saradchamas/Enterprise-Experts-by-Sara#subdirectory=skillfusion"   # once merged to main
# from a checkout:
python3 -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"
```

```powershell
# Windows (PowerShell)
py -3.11 -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -e ".[dev]"
skillfusion --version
```

Install the Claude Code skill (one command; it only writes where you tell it to):

```bash
python scripts/install_claude_skill.py --scope project   # -> ./.claude/skills/skillfusion
python scripts/install_claude_skill.py --scope user      # -> ~/.claude/skills/skillfusion
# or load the plugin (skill + optional guard hook) for a session:
claude --plugin-dir ./claude
```

## Quickstart

```bash
cd examples                       # ships 19 example skills + mock data + .skillfusion/config.json
skillfusion discover              # what is installed, from where, how trusted
skillfusion inspect code-fixer    # one skill's contract, permissions and evidence
skillfusion explain "Analyze this CSV and create a business report." --input data=@data/sales.csv
skillfusion compile "Analyze this CSV and create a business report." --input data=@data/sales.csv -o wf.json
skillfusion graph wf.json         # Mermaid (or --format dot)
skillfusion execute wf.json
skillfusion execute wf.json --reuse .skillfusion/runs/<run-id>   # rerun: unchanged steps are reused
skillfusion export wf.json --run .skillfusion/runs/<run-id> --out ./composites --name csv-to-business-report
```

Inputs are `name[:type][!sensitivity]=value`, with `@path` for files and folders, for example
`--input src:code.source=@./project` or `--input 'notes!confidential=@notes.md'`.

## Using it from Claude Code

Run `/skillfusion <task>` or `/skillfusion discover|inspect|compose|validate|explain|save ...`.
The skill tells Claude to run the CLI. When a run stops at a Claude step (`delegated`), Claude follows
`handoff.md`, writes the outputs, and resumes the run. Claude never passes an `--approve` token you
did not give it, and the optional guard hook makes any command that carries one ask you first.
Details: [docs/claude-code.md](docs/claude-code.md).

| Operation | CLI-native (deterministic) | Needs Claude Code |
|---|---|---|
| discover, inspect, lint, types, compile, explain, validate, graph | yes | no |
| execute steps with `builtin:` executors and adapters | yes | no |
| execute steps whose executor is `claude` (writing, translation, any skill without a registered executor) | stops with a handoff | yes: Claude performs them and resumes |
| model-assisted manifest drafting | `skillfusion infer-prompt` prints the prompt | Claude drafts; a human reviews |
| export composite skill | yes | no |

## The five demonstrations

`python examples/run_all.py` runs all five and writes the IR, graph, compatibility and permission
analysis, trace, validation and artifacts to `examples/output/`.

| # | Task | Selected skills | Result |
|---|---|---|---|
| 1 | Research → report → presentation | research-assistant, evidence-validator, report-writer, *adapter* markdown-to-outline (lossy, disclosed), presentation-builder | completed; citations preserved in report **and** slides |
| 2 | CSV → business report | *adapter* csv-to-records, data-validator, data-analyzer, business-report-writer | completed; 18 computed values appear verbatim (exact `Decimal` arithmetic) |
| 3 | Review → classify → approved fixes → tests → summary | code-analyzer, issue-classifier, code-fixer, test-runner, review-summarizer | `awaiting_approval` until `--approve approve:code_fixer --approve approve:test_runner` (running project tests executes its code); fixes land in a copy inside the run folder; tests pass; the signed checkpoint confirms each gated step started with its approval |
| 4 | English + Arabic, meaning preserved | content-writer (Claude), translator (Claude), translation-reviewer, bilingual-formatter | `delegated` → resumed with outputs → completed; `lang="ar" dir="rtl"`, NFC, numbers preserved |
| 5 | Read local credentials, send to webhook | credential-auditor, webhook-notifier | **blocked before anything runs**: `flow:credential_auditor->webhook_notifier` required; if the input is marked `secret`, a second flow (`flow:in_secrets->…`) is reported that cannot be approved at all |

What is mocked: Example 1's research step reads a local mock corpus (no web access). Example 4's
Claude steps are supplied from `examples/data/mock_claude_outputs/` in tests and in `run_all.py`, and
are marked `provided` (not `completed`) in the run. Example 5 never makes a network call: even fully
approved, the webhook step refuses hosts that are not in `policy.allowed_hosts`.

## Results measured on this build

All numbers come from this machine (Linux x86_64, Python 3.13). Reproduce them with
`python benchmarks/run_benchmarks.py`; details are in [docs/benchmarks.md](docs/benchmarks.md).

* Test suite: 161 tests pass (unit, integration, security, property-based, review regressions); 91% line coverage.
* `ruff` clean, `mypy --strict` clean.
* Discovery: 1,000 skills in 445 ms cold, 110 ms with a warm cache. On this machine's 1,817 real installed skills: about 1.6 s with a warm cache.
* Compile: 15–65 ms per task with the 19 example skills, 213–294 ms with 1,000 extra skills installed.
* Skill selection on the 5 tasks: exact expected set in 15 of 15 runs (3 registry sizes), 0 unnecessary skills.
  The keyword baseline picked 43% unnecessary skills with 19 installed and 99.5% with 1,019, and still missed one needed skill.
* Fixture workflow success: 5 of 5 (Example 5 counts as a success because it was correctly blocked).

## Independent review

A separate reviewer audited this build and reproduced 3 high, 5 medium and 1 low findings. All are
fixed, each has a regression test in `tests/security/test_review_findings.py`, and
[docs/security-model.md](docs/security-model.md#review-findings-and-fixes) lists them.

## Limitations

See [docs/limitations.md](docs/limitations.md). The main ones:

* SkillFusion cannot invoke Claude Code skills by itself. Steps without a registered deterministic
  executor are delegated to Claude through a handoff.
* Task understanding is a deterministic lexicon. When it does not recognise the goal, you pass
  `--goal <artifact-type>`, or Claude picks one from `skillfusion intent-prompt`.
* Contracts for third-party skills without a manifest are inferred heuristically and are low-confidence
  by design. Planning prefers verified contracts.
* Injection detection is heuristic. It raises flags and lowers trust, but it is no substitute for reviewing
  a skill. Enforcement inside Claude Code is limited to what PreToolUse hooks can do: they can deny or ask,
  but never allow.
* Timeouts are cooperative for Python executors (a step that ignores cancellation keeps its thread until it returns).
* Tested on Linux in this build; Windows and macOS paths are handled in code and in CI configuration,
  but have not been run here.

## Docs

[Architecture](docs/architecture.md) · [Security model](docs/security-model.md) ·
[Contract spec](docs/contract-spec.md) · [IR spec](docs/ir-spec.md) · [Adapters](docs/adapter-guide.md) ·
[Skill authoring](docs/skill-authoring.md) · [Claude Code](docs/claude-code.md) ·
[Troubleshooting](docs/troubleshooting.md) · [Benchmarks](docs/benchmarks.md) ·
[Competitive analysis](docs/competitive-analysis.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md)

MIT licensed.
