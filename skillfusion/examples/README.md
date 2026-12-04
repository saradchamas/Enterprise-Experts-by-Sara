# Examples

`skills/` contains 19 small example skills with reviewed capability manifests. `data/` contains mock
inputs: a research corpus (inside the research-assistant skill), a CSV, a Python project with
deliberate problems, a content brief, fake credentials, and "Claude-produced" outputs for Example 4.
`.skillfusion/config.json` trusts `skills/` and turns off the default skill locations, so results do
not depend on what else is installed on your machine.

Run everything and record evidence:

```bash
python run_all.py          # writes output/<n>-<name>/{task.txt, workflow.sfir.json, graph.mmd,
                           #   compile.json, run-phase*.json, trace.jsonl, artifacts/}
```

Or step by step from this folder:

```bash
# 1. Research -> report -> presentation
skillfusion execute "Research a topic, create a structured report, and produce a presentation." \
  --input topic="heat pumps and the electricity grid"

# 2. CSV -> business report
skillfusion execute "Analyze this CSV and create a business report." --input data=@data/sales.csv

# 3. Code review with approval gates (the fixer edits a copy inside the run folder; running the tests executes project code)
skillfusion execute "Review my code, identify problems, fix approved issues, and test the results." \
  --input src:code.source=@data/sample_project                       # -> awaiting_approval (exit 3)
skillfusion execute .skillfusion/runs/<run>/workflow.sfir.json --resume .skillfusion/runs/<run> \
  --approve approve:code_fixer --approve approve:test_runner          # -> completed

# 4. English + Arabic (two Claude steps)
skillfusion execute "Create content in English and Arabic, preserving the original meaning." \
  --input brief=@data/brief.txt                                       # -> delegated (exit 5), see handoff.md
skillfusion execute .skillfusion/runs/<run>/workflow.sfir.json --resume .skillfusion/runs/<run> \
  --provide content_writer.content=data/mock_claude_outputs/content_en.txt \
  --provide translator.translation=data/mock_claude_outputs/translation_ar.txt

# 5. Security conflict
skillfusion compile "Audit my local credentials file and send the report to our webhook." \
  --input secrets=@data/credentials.env.mock                          # -> blocked (exit 3)
skillfusion compile "Audit my local credentials file and send the report to our webhook." \
  --input 'secrets!secret=@data/credentials.env.mock'                 # -> SF410: cannot be approved
```

Failure scenarios covered by `tests/integration/test_examples.py`: research topic with no matching
sources (fails, dependents skipped, nothing reported as validated), CSV with no rows, a translation
that changes numbers or drops a paragraph, resuming the wrong workflow, corrupted checkpoints,
transient failures with bounded retries, timeouts and cancellation.
