# ⚙ harness-eval

**The health check tool Claude Code was missing.**

Audit your entire Claude Code setup in 10 seconds — hook scripts, CLAUDE.md references, skills, memory index, project hygiene, MCP config, and git drift. Zero dependencies. Auto-fixes what it can.

[![Python 3.8+](https://img.shields.io/badge/python-3.8%2B-blue.svg)](https://python.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Claude Code](https://img.shields.io/badge/Claude%20Code-skill-8B5CF6.svg)](https://claude.ai/code)
[![Zero dependencies](https://img.shields.io/badge/dependencies-zero-green.svg)](#)

---

## What it looks like

```
  ╭──────────────────────────────────────────────────────────────╮
  │  ⚙  HARNESS EVAL  ·  Claude Code Health Check  v1.0.0       │
  ╰──────────────────────────────────────────────────────────────╯

  Project: /home/you/yourproject

  ✓ Settings & Hooks      Clean
  ⚠ CLAUDE.md             2 warnings
  ✓ Skills                Clean
  ⚠ Memory                1 warning
  ✓ Project Hygiene       Clean
  · MCP Config            No .mcp.json found
  ✓ Git Drift             Clean

  ──────────────────────────────────────────────────────────────
  Health Score: 85/100  [████████████████████░░░░]  Grade: B
  ──────────────────────────────────────────────────────────────

  WARNINGS
  ⚠ Broken reference: `agents/old_research_agent.py`
     CLAUDE.md:47 — path not found on disk
     Fix: Update or remove the `agents/old_research_agent.py` reference

  ⚠ Broken memory link: [User Role](user_role.md)
     MEMORY.md:3 → user_role.md does not exist
     Fix: Create the file or remove the entry from MEMORY.md
```

---

## Install

```bash
git clone https://github.com/egowlandouroai/claude-harness-eval ~/.claude/skills/harness-eval
```

That's it. The skill is immediately available as `/harness-eval` in Claude Code.

### Manual install (without git)

```bash
mkdir -p ~/.claude/skills/harness-eval/scripts
curl -sSL https://raw.githubusercontent.com/egowlandouroai/claude-harness-eval/main/scripts/harness_eval.py \
  -o ~/.claude/skills/harness-eval/scripts/harness_eval.py
curl -sSL https://raw.githubusercontent.com/egowlandouroai/claude-harness-eval/main/SKILL.md \
  -o ~/.claude/skills/harness-eval/SKILL.md
```

---

## Usage

### As a Claude Code skill (recommended)

Once installed, type in Claude Code:

```
/harness-eval
```

Claude runs the checks and walks you through every finding — explaining what's wrong, why it matters, and how to fix it.

```
/harness-eval --fix          # auto-apply safe fixes
/harness-eval --report       # save HARNESS_REPORT.md
/harness-eval --check hooks  # run a single check
/harness-eval --verbose      # include informational findings
```

### As a standalone CLI

You don't need Claude Code to use the evaluator:

```bash
# Audit current directory
python3 ~/.claude/skills/harness-eval/scripts/harness_eval.py

# Audit a specific project
python3 ~/.claude/skills/harness-eval/scripts/harness_eval.py --dir /path/to/project

# JSON output for scripting or CI
python3 ~/.claude/skills/harness-eval/scripts/harness_eval.py --json

# Auto-fix safe issues
python3 ~/.claude/skills/harness-eval/scripts/harness_eval.py --fix

# Save a shareable report
python3 ~/.claude/skills/harness-eval/scripts/harness_eval.py --report HARNESS_REPORT.md
```

---

## What it checks

| Check | What it looks for | Severity |
|-------|-------------------|----------|
| **Settings & Hooks** | `settings.json` validity, hook script existence, duplicate hooks | FAIL if scripts missing |
| **CLAUDE.md** | Broken backtick path references in all CLAUDE.md files across the project | WARN per broken path |
| **Skills** | Each `~/.claude/skills/*/` has a `SKILL.md` | WARN for orphaned dirs |
| **Memory** | `MEMORY.md` index links resolve to real files; no orphaned memory files | WARN per broken link |
| **Project Hygiene** | `.bak`, `_old`, `_copy`, `Untitled` antipatterns; `.env` files not in `.gitignore` | FAIL for secrets exposure |
| **MCP Config** | `.mcp.json` is valid JSON, each server has `command` or `url` | FAIL for invalid JSON |
| **Git Drift** | Untracked `.env` files, very large uncommitted changesets | FAIL for exposed secrets |

### Scoring

Each issue affects your health score:

- **FAIL** = −20 points · Must fix
- **WARN** = −5 points · Should fix
- **INFO** = cosmetic · Nice to know

| Grade | Score | What it means |
|-------|-------|---------------|
| A+    | 95–100 | Production-ready |
| A     | 90–94  | Solid, minor cleanup possible |
| B     | 80–89  | A few things to tighten up |
| C     | 70–79  | Several issues affecting reliability |
| D     | 60–69  | Real problems that will surface |
| F     | < 60   | Fix immediately |

---

## CI Integration

Add harness-eval to your CI pipeline to catch regressions:

```yaml
# .github/workflows/harness.yml
name: Claude Code Harness Health

on: [push, pull_request]

jobs:
  harness:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Install harness-eval
        run: |
          git clone https://github.com/egowlandouroai/claude-harness-eval \
            ~/.claude/skills/harness-eval
      - name: Run health check
        run: |
          python3 ~/.claude/skills/harness-eval/scripts/harness_eval.py \
            --json | tee harness_report.json
          # Exit code 1 if any FAIL findings
      - name: Upload report
        uses: actions/upload-artifact@v4
        if: always()
        with:
          name: harness-report
          path: harness_report.json
```

---

## FAQ

**Q: Does this require Claude Code or an API key?**  
No. The Python script runs entirely locally with zero external dependencies. Claude Code is only needed if you want to use the `/harness-eval` skill with AI commentary.

**Q: What does "harness" mean?**  
Your Claude Code harness is everything that shapes how Claude behaves in your project: `settings.json` hooks, CLAUDE.md context, installed skills, memory, and MCP servers. A misconfigured harness makes Claude less effective — broken hook scripts never run, stale CLAUDE.md paths confuse Claude, orphaned skills are invisible.

**Q: What does --fix actually do?**  
Only deterministic, safe operations: fixes file permissions on hook scripts, adds `.env` to `.gitignore`. It never deletes files or makes structural changes without your review.

**Q: Why zero dependencies?**  
So it runs anywhere Python 3.8+ is available — CI, remote servers, containers, WSL — without a `pip install` step.

**Q: How do I add a custom check?**  
Fork the repo, copy one of the existing check methods in `harness_eval.py`, add it to `HarnessEval.CHECKS`, and open a PR.

---

## Updating

```bash
cd ~/.claude/skills/harness-eval && git pull
```

---

## Contributing

Issues and PRs are welcome. If you're adding a new check:

1. Add a method `check_<name>(self) -> CheckResult` to `HarnessEval`
2. Add `("<name>", "check_<name>")` to `HarnessEval.CHECKS`
3. Test it: `python3 scripts/harness_eval.py --check <name>`
4. Open a PR with a before/after terminal output showing what it catches

---

## License

MIT — see [LICENSE](LICENSE)

---

*Built by [OuroAI](https://github.com/egowlandouroai) · If this saved you a debugging session, consider starring it ⭐*