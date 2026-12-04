# Contributing

```bash
python -m venv .venv && . .venv/bin/activate     # Windows: .\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pytest                    # all tests
ruff check .              # lint
mypy                      # strict type check of src/
python examples/run_all.py
python benchmarks/run_benchmarks.py
```

Ground rules:

* Never mark a test or check as passing when it did not run. Validation checks return `not_run`.
* New executors go in `runtime/builtin_executors.py`, declare their permissions in code, and need tests.
  Manifests must never be able to supply commands.
* New adapters must be deterministic, raise on missing data, and disclose loss.
* Security-relevant changes need a test in `tests/security/`.
* Keep the runtime standard-library only, plus PyYAML and jsonschema.
* After editing `src/skillfusion/schemas/*.json`, run `python scripts/sync_schemas.py`.
* Regenerate the example skills with `python scripts/make_example_skills.py`.
