# Limitations (v0.2.0)

Implemented and tested here unless a line says otherwise.

* **No direct skill invocation.** A CLI cannot call Claude Code skills. Steps without a registered
  deterministic executor are delegated to Claude through a handoff. Only the bundled builtin
  executors run natively; adding a new one means writing Python (by design, never from a manifest).
* **Task understanding is lexical.** Goals come from a deterministic lexicon. Unusual phrasings
  need `--goal`; `skillfusion intent-prompt` gives Claude a prompt to choose one. There is no
  built-in model call.
* **Inferred contracts are weak.** Third-party skills without manifests get low-confidence I/O
  guesses from their descriptions, and the planner deliberately prefers verified plans.
* **Semantic checks are proxies.** The translation reviewer checks structure (paragraphs, numbers,
  script), not meaning. Citation checks confirm source ids survive, not that claims are true.
* **Heuristic injection detection** can produce false positives or be evaded. On the build machine,
  84 of 1,817 installed third-party skills (4.6%) were flagged, several of them false positives.
* **No OS sandbox.** Builtin steps run in-process. Project tests run as you (with approval) with a
  throwaway HOME/TMP, but network and filesystem access remain.
* **Run folders contain your inputs.** `workflow.sfir.json` in a run folder stores literal input values
  so the run can resume. Exports strip them.
* **Cooperative timeouts.** A timed-out Python step is abandoned, and its thread runs until it returns.
  Subprocess-based steps get a real timeout.
* **`on_failure` supports only `fail`.** Independent branches continue; dependents are skipped.
* **PDF output** uses a minimal Latin-1 writer.
* **Platforms.** Executed on Linux only in this build. Windows and macOS code paths (enterprise skill
  folders, path handling, no shell usage) exist, and the CI matrix covers them, but they have not
  been run here.
* **Live Claude Code session** not exercised end to end. The plugin passes `claude plugin validate`.
* **History-based learning** is deliberately small: skill ranking (±0.2), adapter cost (at most
  doubled), start order of ready steps, one extra retry (max 2) and cost estimates. It never changes
  policy, permissions or which steps a workflow contains beyond tie-breaking.
* **Conditions** exist in hand-written specs only; the planner does not invent them.
* **Reuse** covers adapters and retry-safe deterministic steps with text or JSON outputs. Claude steps
  and steps that produce folders always run again.
* **`memory_mb`** in a manifest is recorded but not enforced.
* **Benchmarks** use synthetic noise skills and a self-labelled compatibility set (20 pairs). They are a
  sanity check, not a general claim about performance.
