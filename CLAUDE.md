# harness-eval — Claude Code Harness Health Check

## Project Overview

A standalone skill for Claude Code that audits the health of a developer's Claude Code setup.
Zero external dependencies. Python 3.8+.

## Key Files

- `scripts/harness_eval.py` — main evaluation engine (all logic lives here)
- `SKILL.md` — Claude Code skill definition (what Claude reads on `/harness-eval`)
- `README.md` — GitHub documentation
- `.github/workflows/ci.yml` — CI: tests on Python 3.8–3.12

## Architecture

```
HarnessEval (class)
  check_settings()       → settings.json + hook scripts
  check_claude_md()      → backtick path references
  check_skills()         → ~/.claude/skills/*/SKILL.md
  check_memory()         → MEMORY.md index integrity
  check_project_hygiene()→ antipatterns + .env exposure
  check_mcp()            → .mcp.json structure
  check_git_drift()      → uncommitted secrets, large changesets
```

Each check returns `CheckResult` with a list of `Finding` objects (PASS/INFO/WARN/FAIL).

## Adding a New Check

1. Add `check_<name>(self) -> CheckResult` method to `HarnessEval`
2. Register it: add `("<name>", "check_<name>")` to `HarnessEval.CHECKS`
3. Test: `python3 scripts/harness_eval.py --check <name> --verbose`
4. Add to README check table
5. Open PR

## Zero-Dependency Rule

`harness_eval.py` must only use Python stdlib. The CI verifies this via AST analysis.
Never add `import requests`, `import rich`, or any third-party package.

## Running Locally

```bash
# Terminal output
python3 scripts/harness_eval.py

# JSON output
python3 scripts/harness_eval.py --json

# Run a specific check
python3 scripts/harness_eval.py --check claude_md

# Self-eval (run on this repo)
python3 scripts/harness_eval.py --dir .
```

## Smoke Test Before PR

```bash
python3 -m py_compile scripts/harness_eval.py
python3 scripts/harness_eval.py --version
python3 scripts/harness_eval.py --json --dir . | python3 -m json.tool > /dev/null
echo "OK"
```
