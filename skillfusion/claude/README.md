# SkillFusion plugin for Claude Code

This plugin adds the `/skillfusion:skillfusion` skill and an optional PreToolUse guard hook.
The skill drives the `skillfusion` command-line tool, which discovers your installed skills,
compiles a task into a typed and permission-checked workflow, runs the deterministic steps, and
hands the steps that need Claude back with exact instructions. It never approves anything on your
behalf: required authorizations are shown to you as `--approve` tokens.

Setup: `pip install skillfusion` so that `skillfusion` is on your PATH, then load the plugin with
`claude --plugin-dir ./claude` or install it from a marketplace. See the repository README for
the full documentation, security model and examples.
