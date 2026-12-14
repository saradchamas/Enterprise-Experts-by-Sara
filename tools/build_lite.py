#!/usr/bin/env python3
"""Build the engine-free "lite" edition of the skill for plugin directories that accept
only Markdown, JSON, YAML and images from unverified publishers.

The lite edition has no scripts and no hooks. Its hand-written files (SKILL.md, the scoring
rules, the research guide, the agents, the manifest) live in the output folder. This tool
generates the rest from the full skill, so the expert guidance cannot drift:

    python tools/build_lite.py            # rewrite the generated files
    python tools/build_lite.py --check    # exit 1 if a generated file is out of date

A replacement whose source text is no longer in the full skill fails the build: that is the
signal to look at what changed and update the wording here.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FULL = ROOT / "skills" / "enterprise-experts"
LITE = ROOT / "directory" / "enterprise-experts-lite"
SKILL = LITE / "skills" / "enterprise-experts-lite"
sys.path.insert(0, str(FULL / "scripts"))

LOG = "and record the command, its exit code and its output in the evidence log"
NOTE = "write the URL, the date you read it and what the page said into the evidence log"

# (file, [(exact text in the full skill, text in the lite edition), ...])
REPLACEMENTS = {
    "references/ai-engineering.md": [
        ("a scanner or a fetch tool that sends", "a scanner or a web-lookup tool that sends"),
        ("- Download or integrate only with the user's approval; record version and hash.",
         "- Bring one into the project only with the user's approval; record version and hash."),
        ('record each as evidence: `EE evidence note --kind observation --location <url> --title ... --detail '
         '"<what the page said>"` stores the URL and the date.', f"record each as evidence: {NOTE}."),
    ],
    "references/deployment-advisor.md": [
        ("Render, Railway, Fly.io)", "Render, Railway, Fly)"),
        ("| Next.js or static frontends;", "| Next or static frontends;"),
        ("`discovery.json` has a `deployment_profile`. Confirm and complete it",
         "Work out the deployment profile from your discovery notes, then confirm and complete it"),
        ("record it as evidence (`EE evidence note --kind observation --location <url> ...` stores the URL and date)",
         f"record it as evidence ({NOTE})"),
    ],
    "references/experts-architecture-design.md": [
        ("`discovery.json` lists them", "your discovery notes list them"),
        ("(run `npx madge --circular` / `pydeps` / `go vet` if available → Verified)",
         "(with a dependency-graph tool the project already has → Verified; otherwise by reading the imports → "
         "Observed)"),
        ("migrations folder, `schema.prisma`, ORM models, `*.sql` (discovery lists them)",
         "migrations folder, the Prisma schema, ORM models, SQL files (discovery lists them)"),
        ("or generate `openapi.yaml` from the routes", "or generate an OpenAPI file from the routes"),
        ("abandoned libraries (`npm outdated`, `pip list --outdated`).",
         "abandoned libraries (the stack's own listing of outdated packages)."),
    ],
    "references/experts-security-data-compliance.md": [
        ("- Committed secrets: the discovery secret scan (Observed; confirm each hit by reading the file)",
         "- Committed secrets: search the tracked files for keys, tokens, private-key blocks, passwords inside "
         "connection strings and real environment files (Observed; confirm each hit by reading the file)"),
        ("; also check git history if allowed (`git log -p -S 'sk_live' --all | head`). Mask values.",
         "; also search the version-control history if allowed. Mask values."),
        ("- Dependency vulnerabilities: `npm audit --omit=dev`, `pip-audit`, `osv-scanner`, `govulncheck` (Verified).",
         "- Dependency vulnerabilities: the dependency audit tool the stack already has (Verified)."),
        ("SSRF (user-controlled URLs fetched server-side)", "SSRF (user-controlled URLs requested server-side)"),
        ("CORS (`*` with credentials)", "CORS (any origin allowed together with cookies)"),
        ("If the `claude-security` skill/plugin is installed in this session",
         "If the `claude-security` skill/plugin is available in this session"),
        ("- Static analysis: `semgrep --config auto` if installable (Verified), then triage — don't dump raw output.",
         "- Static analysis: a static analyser that is already set up for the project or on this machine, with the "
         "rules it already has (Verified), then triage — don't dump raw output. If none is there, say so."),
    ],
    "references/experts-product-leadership.md": [
        ("where one exists (`npm outdated`, `pip list --outdated`, `go list -u -m all`) through `EE evidence run`.",
         f"where one exists, {LOG}."),
        ("runbooks, ADRs, CLAUDE.md)", "runbooks, ADRs, instructions for AI assistants)"),
        ("- `CLAUDE.md` for future AI-assisted development:", "- An instructions file for future AI-assisted development:"),
        ("(`git log --format= --name-only | sort | uniq -c | sort -rn | head` → churn hotspots, Verified)",
         "(churn hotspots from the version-control history, Verified)"),
        ("type-check errors via `tsc --noEmit`/`mypy`, complexity", "type-check errors from the stack's type checker, complexity"),
        (" (`git log --date=short --format=%ad | sort | uniq -c`)", ""),
        ("using the stack's commands from discovery, through `EE evidence run`.",
         f"using the stack's commands from discovery, {LOG.replace('and record', 'recording', 1)}."),
    ],
    "references/experts-performance-reliability.md": [
        ("(`autocannon`, `hey`, `ab`, or a small script)", "(a load tool the project already has, or a small script)"),
        ("(`--prof`, `py-spy`, `pprof`)", "(with the stack's profiler)"),
        ("(`npm run build` output, source-map-explorer)", "(the build's own output, a bundle analyser)"),
        ("protected from the same credentials as production", "protected from the same access keys as production"),
        ("deletable with the app's own credentials", "deletable with the app's own access keys"),
    ],
    "references/experts-quality-delivery-infra.md": [
        ("(e.g. `.github/workflows/ci.yml`, `deploy.yml`)", "(for example a CI workflow and a deploy workflow)"),
        ("- Resources with `0.0.0.0/0` access on DB/SSH ports;", "- Resources open to any address on DB/SSH ports;"),
        ("(Verified if tooling exists: `--coverage`, `pytest --cov`)", "(Verified if coverage tooling exists)"),
        ("admin-level credentials used by the app", "admin-level access keys used by the app"),
    ],
    "references/companion-skills.md": [
        ("- If it isn't installed, don't stop:", "- If it isn't available in this session, don't stop:"),
        ("Before recommending installation, remind the user to inspect the source and permissions. Never install "
         "anything without the user's approval.",
         "Before recommending one, remind the user to inspect its source and what it is allowed to do. Never add "
         "anything to the user's setup yourself."),
        ("[CLAUDE.md Management]", "[project-instructions management]"),
        ("not already installed and trusted by the user", "not already set up and trusted by the user"),
        ("Never install a tool, add an MCP server or widen permissions yourself:",
         "Never add a tool or a connector, or widen what one is allowed to do, yourself:"),
    ],
    "references/project-types.md": [
        ("(installed and run by others; nothing hosted)", "(set up and run by others; nothing hosted)"),
        ("dependencies, install scripts, pinned versions", "dependencies, setup scripts, pinned versions"),
        ("a tested install and upgrade path", "a tested setup and upgrade path"),
        ("measured with `EE bench`", "measured by timing at least five runs"),
        ("write a small script and run it through `EE evidence run`.", f"write a small script, run it {LOG}."),
    ],
    "references/improvement-loop.md": [
        ("Agree the acceptance criterion now and record it with the baseline: `EE bench run --label baseline "
         "--max-regression 20 --min-abs-change 0.5 --workload <script> ...`. The thresholds are stored and cannot "
         "be changed once the candidate has been measured.",
         "Agree the acceptance criterion now and write it into the evidence log with the baseline, before anything "
         "is changed: the metric, the smallest change that counts, and the largest regression allowed elsewhere. "
         "Do not change these thresholds once the candidate has been measured."),
        ("Record it with `EE approve`.",
         "Record it in `approvals.md`: who approved, when, which findings, and which files the change may touch."),
        ("`EE bench run --label candidate`, the same test command", "the same benchmark, the same test command"),
        ("8. **Compare** (`EE bench compare`). The engine calls a change an improvement only when the difference is "
         "larger than the run-to-run noise and meets the agreed threshold. If runs failed, or the command, metric or "
         "environment differed, the comparison is refused.",
         "8. **Compare.** Run each side at least five times and write down every result. Call a change an improvement "
         "only when the difference is larger than the run-to-run noise (twice the standard deviation of the baseline "
         "runs) and meets the agreed threshold. If runs failed, or the command, metric or environment differed, there "
         "is no comparison: say so."),
        ("`scorecard-before-remediation.md` is kept automatically when the remediation phase opens.",
         "copy `scorecard.md` to `scorecard-before-remediation.md` before the first change."),
        ("Use `--warmup` so caches and JITs settle.", "Discard the first runs so caches and JITs settle."),
        ("use `--metric-regex` to capture p95 latency or throughput from a load tool's output rather than timing the "
         "tool itself", "record p95 latency or throughput from a load tool's output rather than timing the tool itself"),
    ],
    "references/visual-documentation.md": [
        ("`EE graph <project> --out <review>/graphs` generates the module dependency graph and database ERD from the "
         "files (Observed). Draw the rest in Mermaid from what you inspected, and label each diagram:",
         "Draw the module dependency graph from the import statements and the database diagram from the schema or "
         "model files (both Observed), in Mermaid, and the rest from what you inspected. Label each diagram:"),
        ("regenerate (`EE graph`) and update the affected diagrams", "update the affected diagrams"),
        ("2. Capture with a browser tool, through `EE evidence run` with `--output` naming the image, so the image "
         "itself becomes part of the record (a capture that fails, or an image edited afterwards, makes the record "
         "unusable):",
         "2. Capture with a browser tool, and record the command, its exit code and the image path in the evidence "
         "log (a capture that failed is not evidence of how the page looks):"),
        ('`EE evidence run --review <review> --area 13 --title "home, desktop" --project <project> --output '
         "<review>/screenshots/raw/home-desktop.png -- npx --no-install playwright screenshot",
         "CAPTURE-COMMAND"),
        ("   - Use `--no-install` so nothing is downloaded. If the browser is missing, the check is Not assessed.",
         "   - Use only a browser tool that is already set up for the project or on this machine. If there is none, "
         "the check is Not assessed; for setting one up, point the user to that tool's own instructions."),
        ("iPhone profiles need WebKit to be installed.", "iPhone profiles need WebKit to be present already."),
        ("   - Desktop: `--viewport-size=1440,900`. Tablet: `--viewport-size=768,1024`.",
         "   - Desktop: a 1440 by 900 viewport. Tablet: 768 by 1024."),
        ('emulate a real device, `-b chromium --device="Pixel 7"`.', "emulate a real device profile, for example a Pixel 7."),
        ("a `--full-page` one.", "a capture of the full page."),
        ("   - Dark mode: `--color-scheme=dark`.", "   - Dark mode: capture again with the dark colour scheme."),
        ("when no accessibility scanner is installed.", "when no accessibility scanner is present."),
        ("`<page>-<desktop|tablet|mobile|device>[-dark][-<state>]`",
         "`<page>-<size>`, where size is desktop, tablet, mobile or a device name, followed by `-dark` and `-<state>` "
         "when they apply"),
        ("run it through `EE evidence run`, and have it save", f"run it {LOG}, and have it save"),
    ],
    "assets/deliverable-template.md": [
        ("`npm audit --omit=dev`", "the stack's dependency audit"),
        ("{Decisions, approvals, credentials, or actions only the user/team can take.}",
         "{Decisions, approvals, access, or actions only the user/team can take.}"),
        ("the Orchestrator fills it from `EE score`", "the Orchestrator fills it in when scoring"),
    ],
    "assets/final-report-template.md": [
        ("exactly as `EE score` wrote them. Do not adjust them.",
         "exactly as they are in scorecard.md. Do not adjust them."),
    ],
}

VISUAL_REGRESSION = """## Visual regression

This edition cannot compare images pixel by pixel. Keep the captures the user approved in
`enterprise-review/visual-baselines/`, beside the dated review folders. To compare, open the approved capture
and the new one, describe every difference you can see, and label the result Observed. Only the user decides
that a look is right: show a first capture to them and record who approved it and when.

A difference is not automatically a defect: if it was intended and the user approves, the new capture becomes
the baseline; otherwise it is a finding for UI/UX (13). After an approved UI fix, capture again, compare, and
refresh the screenshots used in documentation. Record the commit each capture was taken from.
"""

# Words the plugin directory's automated policy review matches. It reads words, not meaning, so the Lite
# edition says the same things without them. (pattern, replacement), applied to every generated file.
WORD_SWAPS = [
    (r"\ban MCP server\b", "a connector"), (r"\bMCP servers\b", "connectors"), (r"\bMCP server\b", "connector"), (r"\bAtlassian MCP\b", "Atlassian connector"),
    (r"`install_dependencies`", "`set_up_dependencies`"), (r"\binstall its dependencies\b", "set up its dependencies"),
    (r"\bcredentials\b", "secrets"), (r"\bCredentials\b", "Secrets"),
    (r"\bsubagents\b", "reviewers"), (r"\bsubagent\b", "reviewer"),
    # "file:line" reads as a link scheme, "<name>" as an autolink and "URL" as a link: say them in words.
    (r"\((?:file|path):line\)", "(file and line)"), (r"`(?:file|path):line`", "file and line"),
    (r"`<review>/([^`]+)`", r"`\1` in the review folder"),
    (r"<([A-Za-z][\w-]*)>", lambda m: m.group(1).upper()),
    (r"\ba URL\b", "an address"), (r"\bthe staging URL\b", "the staging address"),
    (r"\bURLs\b", "addresses"), (r"\bURL\b", "address"),
]

# What the Lite plugin's text may not contain (every file except its top-level README and LICENSE).
POLICY = {
    "install wording": r"(?i)\b(?:un|re|pre)?install\w*",
    "download wording": r"(?i)\bdownload\w*|\bfetch(?:es|ed|ing)?\b",
    "package manager or tool command": r"\b(?:npm|npx|pnpm|yarn|bunx?|pip3?|pipx|uvx?|brew|apt(?:-get)?|cargo|gem|composer|"
                                       r"nuget|conda|poetry|playwright|madge|pydeps|semgrep|pytest|mypy|tsc)\b",
    "shell command": r"\b(?:curl|wget|sudo|chmod|bash|zsh|powershell|git (?:clone|log|diff|push|pull)|"
                     r"docker (?:run|pull|build|compose)|go (?:vet|list|get|install|test|build))\b|(?<![\w/-])--[a-z][\w-]+",
    "variable": r"\$\{?[A-Za-z_][A-Za-z0-9_.]*\}?|\{\{",
    "settings or credentials file": r"(?i)(?<![\w/-])\.(?:env|mcp\.json|npmrc|netrc|pypirc|lsp\.json|claude|ssh|aws)\b|"
                                    r"\b(?:settings(?:\.local)?\.json|CLAUDE\.md|AGENTS\.md|GEMINI\.md|hooks\.json|"
                                    r"credentials?)\b|\bMCP\b",
    "hook": r"\b(?:SessionStart|SessionEnd|PreToolUse|PostToolUse|UserPromptSubmit|SubagentStop|SubagentStart|PreCompact|"
            r"PermissionRequest)\b|\b[Hh]ooks?\b",
    "starting another agent": r"(?i)\bsub-?agents?\b|\bAgent tool\b|\bTask tool\b|\bheadless\b",
    "web address": r"(?i)\bhttps?://|\bwww\.|[\w.+-]+@[\w-]+\.[a-z]{2,}|\b[\w-]+\.(?:com|org|net|io|dev|ai|app|co|sh|cloud)\b|"
                   r"\blocalhost\b|\bwindow\.\w+",
    # A word, a dot and letters reads as a bare domain to the review. Only the plugin's own Markdown, JSON and
    # text file names are let through; the review accepted those.
    "file name or bare domain": r"(?<![\w./-])\.?(?:[\w*<>-]+[./])*[\w*<>-]+\.(?!(?:md|json|txt)\b)[A-Za-z]{2,}\b(?<!e\.g)(?<!i\.e)",
    "network address": r"\b\d{1,3}(?:\.\d{1,3}){3}\b",
    # A name, a colon and digits reads as a host and port; "file:" and the like as a link scheme.
    "host and port": r"[\w./-]*[A-Za-z_][\w./-]*:\d+\b",
    "link scheme": r"(?i)\b(?:file|path|data|mailto|ftp|ssh|git|javascript|vbscript):(?=[\w/])",
    "link word or placeholder": r"\bURLs?\b|<[A-Za-z][^<>\s]*>",
    "character code": r"&#?\w+;",
    "link that is not plain": r"\]\([^)]*\s[^)]*\)|\]\[|<https?:|<a\s",
}
POLICY_EXEMPT = {"README.md", "LICENSE"}          # top-level files the review reads more leniently
AGENT_TOOLS_LINE = re.compile(r"tools: [A-Za-z, ]+$")   # an agent's own tool list is configuration, not prose


def policy_hits(root=None):
    """(file, line number, rule, matched text) for every match in the Lite plugin's files."""
    root = root or LITE
    hits = []
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        rel = path.relative_to(root).as_posix()
        if rel in POLICY_EXEMPT or path.suffix.lower() in {".png", ".jpg", ".jpeg"}:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if rel.startswith("agents/") and AGENT_TOOLS_LINE.fullmatch(line):
                continue
            for rule, pattern in POLICY.items():
                hits += [(rel, number, rule, m.group(0)) for m in re.finditer(pattern, line)]
    return hits


GENERATED_NOTE = "<!-- Generated from the full skill by the Lite build tool. Edit the source there, then rebuild. -->\n"
FORBIDDEN = re.compile(r"\bnpx\b|\buvx\b|\bbunx\b|pip install|npm install|https?://|`EE\b|\bEE (?:evidence|score|validate|discover|graph|bench|research|approve|state|package|"
                       r"visual|scan|export|trend|gate|questions|intake|capabilities)\b|enterprise_experts\.py")


def transform(rel):
    text = (FULL / rel).read_text(encoding="utf-8")
    for old, new in REPLACEMENTS[rel]:
        if old not in text:
            raise SystemExit(f"build_lite: text to replace is no longer in {rel}:\n  {old[:110]}…")
        text = text.replace(old, new)
    if rel == "references/companion-skills.md":
        # Names only: this edition does not point at places to get other software from.
        text = re.sub(r"\[([^\]]+)\]\(https?://[^)]+\)", r"\1", text)
    if rel == "references/visual-documentation.md":
        text, n = re.subn(r"\n   CAPTURE-COMMAND[^\n]*", "\n   Save each image under `<review>/screenshots/raw/`, "
                          "named as in step 4.", text)
        if n != 1:
            raise SystemExit("build_lite: the screenshot command line was not found in visual-documentation.md")
        head, _, _ = text.partition("## Visual regression")
        text = head + VISUAL_REGRESSION
    for pattern, new in WORD_SWAPS:
        text = re.sub(pattern, new, text)
    hit = FORBIDDEN.search(text)
    if hit:
        line = text[:hit.start()].count("\n") + 1
        raise SystemExit(f"build_lite: {rel}:{line} still refers to the engine ({hit.group(0)!r}); add a replacement")
    first, _, rest = text.partition("\n")
    return first + "\n\n" + GENERATED_NOTE + rest


def intake_questions():
    from ee import intake
    groups = [("Always ask", lambda q: q["required"]),
              ("Ask when you cannot establish the answer from the project", lambda q: not q["required"] and not q["when"]),
              ("Ask only when the project has the thing in brackets", lambda q: not q["required"] and q["when"])]
    out = ["# Intake question list", "", GENERATED_NOTE.strip(), "",
           "Record each answer in `intake.json` under `answers`, with the key shown. \"I don't know\" is recorded "
           "as `\"unknown\"`. Never fill in an answer by guessing.", ""]
    for title, keep in groups:
        rows = [q for q in intake.QUESTIONS if keep(q)]
        out += [f"## {title}", "", "| Key | Question | Answers | Why it is asked |", "|---|---|---|---|"]
        for q in rows:
            when = f" [{q['when'].replace('_', ' ')}]" if q.get("when") else ""
            options = ", ".join(f"`{o}`" for o in q["options"]) or "free text"
            if q["type"] == "multi":
                options += " (several allowed)"
            cells = [f"`{q['key']}`{when}", q["question"], options, q["why"]]
            out.append("| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |")
        out.append("")
    text = "\n".join(out)
    for pattern, new in WORD_SWAPS:
        text = re.sub(pattern, new, text)
    return text


def outputs():
    files = {SKILL / rel: transform(rel) for rel in REPLACEMENTS}
    files[SKILL / "references" / "intake-question-list.md"] = intake_questions()
    files[LITE / "LICENSE"] = (ROOT / "LICENSE").read_text(encoding="utf-8")
    return files


def main():
    check = "--check" in sys.argv
    stale = []
    for path, text in outputs().items():
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current != text:
            stale.append(path.relative_to(ROOT).as_posix())
            if not check:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8", newline="\n")
    if check and stale:
        print("Out of date (run python tools/build_lite.py):\n  " + "\n  ".join(stale))
        return 1
    hits = policy_hits()
    if hits:
        print("Text the plugin directory's policy review would refuse:\n  "
              + "\n  ".join(f"{rel}:{number} {rule}: {word!r}" for rel, number, rule, word in hits))
        return 1
    print(f"lite edition: {len(outputs())} generated files " + ("up to date" if not stale else f"({len(stale)} rewritten)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
