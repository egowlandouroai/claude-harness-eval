---
name: harness-eval
version: 1.0.0
description: "Audit your Claude Code setup for broken hooks, stale CLAUDE.md references, orphaned skills, memory drift, secrets exposure, and project hygiene antipatterns. Auto-fixes safe issues and produces a shareable health report."
argument-hint: "[--fix] [--report [PATH]] [--check NAME] [--verbose] [--json]"
---

# /harness-eval — Claude Code Harness Health Check

When this skill is invoked, run a comprehensive health audit of the user's Claude Code configuration and project setup.

## Execution

Run the evaluation engine and capture its JSON output:

```bash
python3 ~/.claude/skills/harness-eval/scripts/harness_eval.py --json
```

Parse the JSON. Then:

1. **Present a clean summary table** showing each check's status (PASS / WARN / FAIL / SKIP).
2. **For each FAIL** — explain WHY it matters (not just what it is), give the exact fix command, and mark it as must-fix.
3. **For each WARN** — explain the risk and recommended fix. Mark as should-fix.
4. **Give an overall assessment**: is this setup ready for production work?

## Arguments

| Argument | Action |
|----------|--------|
| `/harness-eval` | Run all 7 checks, present results |
| `/harness-eval --fix` | Run checks, auto-apply safe fixes, re-run to confirm |
| `/harness-eval --report` | Run checks and save `HARNESS_REPORT.md` |
| `/harness-eval --report PATH` | Save report to a specific path |
| `/harness-eval --check NAME` | Run one check only: `settings`, `claude_md`, `skills`, `memory`, `hygiene`, `mcp`, `git_drift` |
| `/harness-eval --verbose` | Include INFO-level findings |

Pass any argument the user provides directly to the script.

## What the script checks

| Check | What it looks for |
|-------|-------------------|
| `settings` | `settings.json` validity, hook script existence, duplicate hooks, ORGANIZATION.yaml enforcement phase |
| `claude_md` | Broken backtick path references in all CLAUDE.md files across the project |
| `skills` | Each `~/.claude/skills/*/` has a `SKILL.md` — orphaned directories cause silent failures |
| `memory` | `MEMORY.md` index links resolve to real files; no orphaned `.md` files |
| `hygiene` | `.bak`, `_old`, `_copy`, `Untitled` antipatterns; `.env` files not gitignored |
| `mcp` | `.mcp.json` is valid JSON and each server has a `command` or `url` |
| `git_drift` | Untracked `.env` files, large uncommitted changesets, bulk generated markers |

## Scoring

- **FAIL** = −20 points each (must fix)
- **WARN** = −5 points each (should fix)
- Score = 100 − (fails × 20) − (warns × 5), floor 0
- Grades: A+ (95+) · A (90+) · B (80+) · C (70+) · D (60+) · F (<60)

## After presenting results

Ask the user:
- "Want me to auto-fix the safe issues? (run with --fix)"
- "Want a shareable markdown report? (run with --report)"

If the user says yes to fixing, run the script with `--fix`, then show what was changed.

## If the script is not found

If `~/.claude/skills/harness-eval/scripts/harness_eval.py` does not exist, tell the user to install it:

```bash
git clone https://github.com/egowlandouroai/claude-harness-eval ~/.claude/skills/harness-eval
```

Then retry.
