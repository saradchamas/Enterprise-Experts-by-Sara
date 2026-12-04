# Writing adapters

An adapter converts one artifact type to another **deterministically**. If a conversion needs
judgement (summarising, translating, choosing what matters), it is not an adapter. Make it a
skill, usually with `executor: "claude"`.

```python
from skillfusion.adapters.builtin import default_adapters
from skillfusion.adapters.registry import Adapter, AdapterError

def tsv_to_records(text: str) -> dict:
    lines = [l.split("\t") for l in text.splitlines() if l]
    if not lines:
        raise AdapterError("empty TSV")            # never invent data
    head, *rows = lines
    return {"columns": head, "rows": [dict(zip(head, r)) for r in rows]}

reg = default_adapters()
reg.register(Adapter("tsv-to-records", "text.plain", "table.records", tsv_to_records,
                     preserves=("all columns", "all rows")))
```

Pass the registry to `compile_task(..., adapters=reg)` and `Orchestrator(adapters=reg)`.

## Rules

* Validate input and raise `AdapterError` on anything missing. Do not fill in defaults that look like data.
* Set `lossy=True` and a precise `loss_note` if anything is dropped or condensed. The compiler reports
  it (SF206), the edge is marked `lossy`, the note is recorded in each artifact's provenance, and
  `--no-lossy` forbids it.
* Never drop fields silently. If a field must be dropped, say which one in `loss_note`.
* Adapters cannot hold permissions. An adapter that needs I/O is a skill.
* Outputs are validated against the target type's JSON Schema at runtime.
* The planner prefers the shortest non-lossy chain, at most 3 adapters long.

## Builtin adapters

| name | from → to | lossy |
|---|---|---|
| `csv-to-records` | `text.csv` → `table.records` | no (numbers kept as exact text) |
| `findings-to-markdown` | `research.findings.validated` → `document.markdown` | no |
| `markdown-to-outline` | `document.markdown` → `presentation.outline` | yes (prose condensed to bullets) |
| `records-to-markdown` | `table.records` → `document.markdown` | no |
| `json-to-markdown` | `application.json` → `text.markdown` | no |
