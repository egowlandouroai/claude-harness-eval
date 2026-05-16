#!/usr/bin/env python3
"""
harness_eval.py — Claude Code Harness Health Check

Audits your Claude Code setup for:
  • Broken hook scripts in settings.json
  • Stale path references in CLAUDE.md files
  • Skills missing SKILL.md
  • Memory index (MEMORY.md) integrity
  • Project hygiene antipatterns (.bak, _old, .env exposure)
  • MCP config validity
  • Git drift patterns

Usage:
  python3 harness_eval.py              # Pretty terminal output
  python3 harness_eval.py --json       # Machine-readable JSON
  python3 harness_eval.py --fix        # Auto-apply safe fixes
  python3 harness_eval.py --report     # Save HARNESS_REPORT.md
  python3 harness_eval.py --check hooks  # Run a single check
  python3 harness_eval.py --verbose    # Include informational findings

Zero external dependencies · Python 3.8+ · MIT License
https://github.com/egowlandouroai/claude-harness-eval
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

# ─── Version ──────────────────────────────────────────────────────────────────

VERSION = "1.0.0"
REPO    = "https://github.com/egowlandouroai/claude-harness-eval"

# ─── Platform detection ───────────────────────────────────────────────────────

def _claude_dir() -> Path:
    """Locate the Claude Code config directory across platforms."""
    # WSL / Linux / macOS
    standard = Path.home() / ".claude"
    if standard.exists():
        return standard
    # Windows native
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA", "")
        if appdata:
            win = Path(appdata) / "Claude"
            if win.exists():
                return win
    return standard  # best guess even if it doesn't exist yet


CLAUDE_DIR    = _claude_dir()
SETTINGS_FILE = CLAUDE_DIR / "settings.json"
SKILLS_DIR    = CLAUDE_DIR / "skills"
MEMORY_DIR    = CLAUDE_DIR / "memory"

# ─── ANSI colors ──────────────────────────────────────────────────────────────

_TTY = hasattr(sys.stdout, "isatty") and sys.stdout.isatty() \
       and os.environ.get("NO_COLOR") is None \
       and os.environ.get("TERM") != "dumb"


class C:
    RED     = "\033[91m" if _TTY else ""
    YELLOW  = "\033[93m" if _TTY else ""
    GREEN   = "\033[92m" if _TTY else ""
    BLUE    = "\033[94m" if _TTY else ""
    CYAN    = "\033[96m" if _TTY else ""
    MAGENTA = "\033[95m" if _TTY else ""
    BOLD    = "\033[1m"  if _TTY else ""
    DIM     = "\033[2m"  if _TTY else ""
    RESET   = "\033[0m"  if _TTY else ""


# ─── Data model ───────────────────────────────────────────────────────────────

@dataclass
class Finding:
    level: str        # PASS | INFO | WARN | FAIL
    check: str
    title: str
    detail: str = ""
    fix: str = ""     # human-readable fix description
    fix_cmd: str = "" # shell command to copy-paste
    fix_fn: Optional[Callable[[], None]] = field(default=None, repr=False)


@dataclass
class CheckResult:
    name: str
    label: str
    status: str  # PASS | WARN | FAIL | SKIP
    findings: List[Finding] = field(default_factory=list)
    skipped_reason: str = ""


# ─── Evaluator ────────────────────────────────────────────────────────────────

class HarnessEval:

    def __init__(self, project_dir: Optional[Path] = None):
        self.project_dir = (project_dir or Path.cwd()).resolve()
        self.results: List[CheckResult] = []

    # ── 1. Settings & Hooks ───────────────────────────────────────────────────

    def check_settings(self) -> CheckResult:
        """Validate settings.json: JSON syntax, hook script existence, duplicates."""
        label = "Settings & Hooks"
        findings: List[Finding] = []

        if not SETTINGS_FILE.exists():
            return CheckResult("settings", label, "SKIP",
                               skipped_reason="~/.claude/settings.json not found")

        try:
            raw = SETTINGS_FILE.read_text(encoding="utf-8")
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            findings.append(Finding(
                level="FAIL", check="settings",
                title="settings.json contains invalid JSON",
                detail=str(exc),
                fix="Open settings.json and fix the syntax error",
                fix_cmd=f"python3 -m json.tool \"{SETTINGS_FILE}\"",
            ))
            return CheckResult("settings", label, "FAIL", findings)

        hooks = data.get("hooks", {})
        seen: Dict[str, int] = {}

        for event, hook_list in hooks.items():
            if not isinstance(hook_list, list):
                continue
            for hook in hook_list:
                if not isinstance(hook, dict):
                    continue

                # Track duplicates by matcher+event
                key = f"{event}:{hook.get('matcher', '') or hook.get('name', '')}"
                seen[key] = seen.get(key, 0) + 1

                cmd = hook.get("command", "") or hook.get("script", "") or ""
                if not cmd:
                    continue

                # Extract absolute script paths (require known Unix root dirs to avoid partial matches)
                for path_str in re.findall(
                    r"(?:^|\s)(/(?:home|usr|etc|opt|root|Users)[^\s\"']+\.(?:py|sh|js|ts|rb))",
                    cmd
                ):
                    p = Path(path_str)
                    if not p.exists():
                        findings.append(Finding(
                            level="FAIL", check="settings",
                            title=f"Hook script not found: {p.name}",
                            detail=f"Event '{event}' → {path_str} (does not exist)",
                            fix="Create the missing script or update the hook command",
                            fix_cmd=f"ls -la {path_str}",
                        ))
                    elif p.suffix == ".sh" and not os.access(p, os.X_OK):
                        findings.append(Finding(
                            level="WARN", check="settings",
                            title=f"Hook script is not executable: {p.name}",
                            detail=f"{path_str} exists but is not executable",
                            fix="Grant execute permission",
                            fix_cmd=f"chmod +x {path_str}",
                            fix_fn=lambda _p=p: _p.chmod(_p.stat().st_mode | 0o111),
                        ))

        # Duplicate hook entries
        for key, count in seen.items():
            if count > 1:
                event, name = key.split(":", 1)
                findings.append(Finding(
                    level="WARN", check="settings",
                    title=f"Duplicate hook: '{name}' appears {count}× under '{event}'",
                    detail="Duplicate hooks fire multiple times per event",
                    fix="Remove the duplicate entry in settings.json",
                ))

        # ORGANIZATION.yaml enforcement phase (if project uses placement guard)
        org_yaml = self.project_dir / "ORGANIZATION.yaml"
        if org_yaml.exists():
            text = org_yaml.read_text(encoding="utf-8", errors="replace")
            m = re.search(r"enforcement_phase:\s*(\d+)", text)
            if m and int(m.group(1)) < 2:
                phase = m.group(1)
                findings.append(Finding(
                    level="WARN", check="settings",
                    title=f"Placement guard is silent (enforcement_phase: {phase})",
                    detail="Phase 1 = report-only (no warnings). Advance to phase 2 or 3.",
                    fix="Advance enforcement_phase to 2 (warn) in ORGANIZATION.yaml",
                    fix_cmd=f"sed -i 's/enforcement_phase: {phase}/enforcement_phase: 2/' \"{org_yaml}\"",
                ))

        status = _rollup(findings)
        return CheckResult("settings", label, status, findings)

    # ── 2. CLAUDE.md ─────────────────────────────────────────────────────────

    def check_claude_md(self) -> CheckResult:
        """Scan CLAUDE.md files for broken backtick path references."""
        label = "CLAUDE.md"
        findings: List[Finding] = []

        # Find all CLAUDE.md files, excluding noise dirs
        # .claude/ is workspace metadata (worktrees, settings) — not project source
        _NOISE = {".git", "node_modules", ".venv", "venv", "__pycache__",
                  "dist", "build", ".tox", ".cache", ".next", ".claude", ".yarn"}

        all_files = []
        for f in self.project_dir.rglob("CLAUDE.md"):
            try:
                rel_parts = f.relative_to(self.project_dir).parts
            except ValueError:
                continue
            if not any(p in _NOISE for p in rel_parts):
                all_files.append(f)

        if not all_files:
            findings.append(Finding(
                level="WARN", check="claude_md",
                title="No CLAUDE.md found at project root",
                detail="CLAUDE.md gives Claude context about your project. Without it, Claude works blind.",
                fix="Create a CLAUDE.md at your project root",
                fix_cmd="touch CLAUDE.md",
            ))
            return CheckResult("claude_md", label, "WARN", findings)

        # Backtick path pattern: must contain at least one `/` to be a path
        # (bare filenames like `router.py` are NOT paths and should not be checked)
        _PATH_RE = re.compile(r"`([a-zA-Z_][a-zA-Z0-9_./-]+/[a-zA-Z0-9_./-]+)`")
        # Skip URLs and version strings
        _SKIP_RE = re.compile(r"^(https?://|ftp://|\d+\.\d+|@[a-z-]+/)")

        for claude_file in all_files:
            try:
                text = claude_file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue

            root = claude_file.parent

            for lineno, line in enumerate(text.splitlines(), 1):
                for m in _PATH_RE.finditer(line):
                    ref = m.group(1).strip()
                    if _SKIP_RE.search(ref):
                        continue
                    if len(ref) > 120:  # skip absurdly long matches
                        continue

                    ref_path = Path(ref)

                    # Check existence: relative to file dir, project root, or as module
                    exists = (
                        (root / ref).exists()
                        or (self.project_dir / ref).exists()
                        # Module reference without .py extension
                        or (root / ref_path.with_suffix(".py")).exists()
                        or (self.project_dir / ref_path.with_suffix(".py")).exists()
                    )

                    if not exists:
                        try:
                            rel = claude_file.relative_to(self.project_dir)
                        except ValueError:
                            rel = claude_file
                        findings.append(Finding(
                            level="WARN", check="claude_md",
                            title=f"Broken reference: `{ref}`",
                            detail=f"{rel}:{lineno} — path not found on disk",
                            fix=f"Update or remove the `{ref}` reference",
                        ))

        status = _rollup(findings)
        return CheckResult("claude_md", label, status, findings)

    # ── 3. Skills ─────────────────────────────────────────────────────────────

    def check_skills(self) -> CheckResult:
        """Verify each installed skill has a SKILL.md."""
        label = "Skills"
        findings: List[Finding] = []

        if not SKILLS_DIR.exists():
            return CheckResult("skills", label, "SKIP",
                               skipped_reason=f"{SKILLS_DIR} not found")

        skill_dirs = sorted(d for d in SKILLS_DIR.iterdir() if d.is_dir())

        if not skill_dirs:
            findings.append(Finding(
                level="INFO", check="skills",
                title="No skills installed",
                detail=f"~/.claude/skills/ is empty",
                fix=f"Browse skills at {REPO}",
            ))
            return CheckResult("skills", label, "PASS", findings)

        for d in skill_dirs:
            skill_md = d / "SKILL.md"
            if not skill_md.exists():
                findings.append(Finding(
                    level="WARN", check="skills",
                    title=f"Orphaned skill directory: {d.name}",
                    detail=f"~/.claude/skills/{d.name}/ has no SKILL.md — Claude won't recognize it",
                    fix="Add a SKILL.md or remove the directory",
                    fix_cmd=f"rm -rf ~/.claude/skills/{d.name}",
                ))

        status = _rollup(findings)
        return CheckResult("skills", label, status, findings)

    # ── 4. Memory ─────────────────────────────────────────────────────────────

    def check_memory(self) -> CheckResult:
        """Check memory directories for MEMORY.md index integrity."""
        label = "Memory"
        findings: List[Finding] = []

        # Collect candidate memory directories
        memory_dirs: List[Path] = []
        if MEMORY_DIR.exists():
            memory_dirs.append(MEMORY_DIR)

        # Per-project memory: ~/.claude/projects/<slug>/memory/
        projects_dir = CLAUDE_DIR / "projects"
        if projects_dir.exists():
            for proj in projects_dir.iterdir():
                pm = proj / "memory"
                if pm.exists() and pm not in memory_dirs:
                    memory_dirs.append(pm)

        # Local project memory: .claude/memory/
        local_memory = self.project_dir / ".claude" / "memory"
        if local_memory.exists() and local_memory not in memory_dirs:
            memory_dirs.append(local_memory)

        if not memory_dirs:
            return CheckResult("memory", label, "SKIP",
                               skipped_reason="No memory directories found")

        _LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+\.md)\)")

        for memory_dir in memory_dirs:
            index = memory_dir / "MEMORY.md"
            if not index.exists():
                # Only warn about the global memory dir
                if memory_dir == MEMORY_DIR:
                    findings.append(Finding(
                        level="INFO", check="memory",
                        title="Global memory dir has no MEMORY.md index",
                        detail=f"{memory_dir} exists but has no index file",
                        fix="Create MEMORY.md as an index of your memory files",
                    ))
                continue

            try:
                text = index.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue

            # Check for broken links
            for lineno, line in enumerate(text.splitlines(), 1):
                for m in _LINK_RE.finditer(line):
                    title_txt, target = m.group(1), m.group(2)
                    target_path = memory_dir / target
                    if not target_path.exists():
                        findings.append(Finding(
                            level="WARN", check="memory",
                            title=f"Broken memory link: [{title_txt}]({target})",
                            detail=f"MEMORY.md:{lineno} → {target} does not exist",
                            fix=f"Create the file or remove the entry from MEMORY.md",
                        ))

            # Detect orphaned .md files not in the index
            indexed = {m.group(2) for m in _LINK_RE.finditer(text)}
            on_disk = {f.name for f in memory_dir.glob("*.md") if f.name != "MEMORY.md"}
            for orphan in sorted(on_disk - indexed):
                findings.append(Finding(
                    level="INFO", check="memory",
                    title=f"Unindexed memory file: {orphan}",
                    detail=f"{orphan} is in the memory dir but not referenced in MEMORY.md",
                    fix="Add an entry to MEMORY.md or delete the file",
                    fix_cmd=f"rm \"{memory_dir / orphan}\"",
                ))

        status = _rollup(findings)
        return CheckResult("memory", label, status, findings)

    # ── 5. Project Hygiene ────────────────────────────────────────────────────

    def check_project_hygiene(self) -> CheckResult:
        """Scan for file antipatterns and potential secrets exposure."""
        label = "Project Hygiene"
        findings: List[Finding] = []

        _NOISE = {".git", "node_modules", ".venv", "venv", "__pycache__",
                  "dist", "build", ".tox", ".cache", ".next", ".yarn"}

        ANTIPATTERNS: List[Tuple[str, str, str, str]] = [
            (r"\.bak$",     "WARN", "Backup file",       "Use git history instead of .bak files"),
            (r"\.tmp$",     "WARN", "Temp file",          "Move to /tmp or .gitignore it"),
            (r"_old\.",     "WARN", "Old-version copy",   "Delete it — git history is your backup"),
            (r"_copy\.",    "WARN", "Unnamed duplicate",  "Rename or delete the copy"),
            (r"_backup\.",  "WARN", "Redundant backup",   "Use git history instead"),
            (r"final_v\d",  "WARN", "Versioned 'final'",  "Use git tags instead of final_v2"),
            (r"Untitled",   "WARN", "Untitled file",      "Name the file or delete it"),
        ]

        # Cap per-pattern to avoid flooding the output
        seen_patterns: Dict[str, int] = {}

        for path in self.project_dir.rglob("*"):
            if path.is_dir() or any(p in _NOISE for p in path.parts):
                continue
            for pattern, level, title, fix in ANTIPATTERNS:
                if re.search(pattern, path.name, re.IGNORECASE):
                    seen_patterns[pattern] = seen_patterns.get(pattern, 0) + 1
                    if seen_patterns[pattern] <= 2:
                        try:
                            rel = path.relative_to(self.project_dir)
                        except ValueError:
                            rel = path
                        findings.append(Finding(
                            level=level, check="hygiene",
                            title=f"{title}: {rel}",
                            fix=fix,
                        ))
                    elif seen_patterns[pattern] == 3:
                        # Summarize the rest
                        findings.append(Finding(
                            level=level, check="hygiene",
                            title=f"…and more files matching `{pattern}` pattern",
                            detail="Run with --verbose to see all matches",
                            fix=fix,
                        ))

        # .env files that aren't gitignored
        gitignore = self.project_dir / ".gitignore"
        gi_content = ""
        if gitignore.exists():
            try:
                gi_content = gitignore.read_text(encoding="utf-8", errors="replace")
            except OSError:
                pass

        for env_file in self.project_dir.glob(".env*"):
            if env_file.name in (".env.example", ".env.sample", ".env.template", ".env.test"):
                continue
            env_ignored = any(
                pat in gi_content for pat in (".env", "*.env", ".env*", f"{env_file.name}")
            )
            if not env_ignored:
                findings.append(Finding(
                    level="FAIL", check="hygiene",
                    title=f"Potential secrets exposure: {env_file.name} not in .gitignore",
                    detail=f"{env_file.name} exists but is not covered by .gitignore — "
                           f"a single `git add .` could leak credentials",
                    fix="Add .env to .gitignore immediately",
                    fix_cmd='echo ".env\\n.env.*\\n!.env.example" >> .gitignore',
                    fix_fn=lambda gi=gitignore: _fix_add_env_gitignore(gi),
                ))

        # Large temp directory accumulation
        for tmp_name in (".tmp", "tmp", ".temp"):
            tmp_dir = self.project_dir / tmp_name
            if tmp_dir.is_dir():
                count = sum(1 for _ in tmp_dir.rglob("*") if _.is_file())
                if count > 15:
                    findings.append(Finding(
                        level="WARN", check="hygiene",
                        title=f"Temp directory accumulation: {tmp_name}/ ({count} files)",
                        detail=f"Large temp dirs slow down file searches and waste disk space",
                        fix=f"Review and clean {tmp_name}/",
                        fix_cmd=f"rm -rf \"{tmp_dir}\"",
                    ))

        status = _rollup(findings)
        return CheckResult("hygiene", label, status, findings)

    # ── 6. MCP Config ─────────────────────────────────────────────────────────

    def check_mcp(self) -> CheckResult:
        """Validate .mcp.json structure if present."""
        label = "MCP Config"
        findings: List[Finding] = []

        # Prefer project-level .mcp.json, fall back to home dir
        candidates = [
            self.project_dir / ".mcp.json",
            Path.home() / ".mcp.json",
            CLAUDE_DIR / "mcp.json",
        ]
        mcp_file = next((p for p in candidates if p.exists()), None)
        if not mcp_file:
            return CheckResult("mcp", label, "SKIP",
                               skipped_reason="No .mcp.json found")

        try:
            data = json.loads(mcp_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            findings.append(Finding(
                level="FAIL", check="mcp",
                title=f"{mcp_file.name} contains invalid JSON",
                detail=str(exc),
                fix="Fix the JSON syntax error",
                fix_cmd=f"python3 -m json.tool \"{mcp_file}\"",
            ))
            return CheckResult("mcp", label, "FAIL", findings)

        servers = data.get("mcpServers") or data.get("servers") or {}
        if not isinstance(servers, dict):
            findings.append(Finding(
                level="WARN", check="mcp",
                title="No mcpServers section found in .mcp.json",
                detail="Expected a 'mcpServers' object",
            ))
            return CheckResult("mcp", label, "WARN", findings)

        for name, config in servers.items():
            if not isinstance(config, dict):
                continue
            if "command" not in config and "url" not in config:
                findings.append(Finding(
                    level="WARN", check="mcp",
                    title=f"MCP server '{name}' has no command or url",
                    detail=f"Server '{name}' has no transport defined — it won't connect",
                    fix=f"Add 'command' (local) or 'url' (remote) to '{name}' config",
                ))
            # Check local command path exists
            cmd = config.get("command", "")
            if cmd and os.sep in cmd:
                cmd_p = Path(cmd)
                if not cmd_p.exists():
                    findings.append(Finding(
                        level="WARN", check="mcp",
                        title=f"MCP server '{name}' command not found: {cmd_p.name}",
                        detail=f"command path '{cmd}' does not exist on disk",
                        fix=f"Install or correct the path for MCP server '{name}'",
                    ))

        status = _rollup(findings)
        return CheckResult("mcp", label, status, findings)

    # ── 7. Git Drift ──────────────────────────────────────────────────────────

    def check_git_drift(self) -> CheckResult:
        """Check for concerning patterns in the working tree state."""
        label = "Git Drift"
        findings: List[Finding] = []

        try:
            probe = subprocess.run(
                ["git", "-C", str(self.project_dir), "rev-parse", "--is-inside-work-tree"],
                capture_output=True, text=True, timeout=5,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return CheckResult("git_drift", label, "SKIP",
                               skipped_reason="git not available")

        if probe.returncode != 0:
            return CheckResult("git_drift", label, "SKIP",
                               skipped_reason="Not a git repository")

        try:
            status_out = subprocess.run(
                ["git", "-C", str(self.project_dir), "status", "--porcelain"],
                capture_output=True, text=True, timeout=15,
            ).stdout
        except subprocess.TimeoutExpired:
            return CheckResult("git_drift", label, "SKIP",
                               skipped_reason="git status timed out")

        lines = [ln for ln in status_out.splitlines() if ln.strip()]
        total = len(lines)

        if total == 0:
            return CheckResult("git_drift", label, "PASS")

        # Classify
        exposed_env: List[str] = []
        bulk_markers: List[str] = []
        untracked = sum(1 for ln in lines if ln.startswith("??"))
        modified  = sum(1 for ln in lines if ln[:2].strip() == "M")

        for line in lines:
            code     = line[:2].strip()
            filename = line[3:].strip().split(" -> ")[-1]  # handle renames

            if re.search(r"(?:^|/)\.env(?:\.|$)", filename) and code in ("??", "A", "AM"):
                exposed_env.append(filename)

            if re.search(r"content_campaign_brief_consumed.*\.json$", filename):
                bulk_markers.append(filename)

        if exposed_env:
            findings.append(Finding(
                level="FAIL", check="git_drift",
                title=f"Untracked .env file(s): {', '.join(exposed_env[:3])}",
                detail="Untracked .env files can be accidentally committed with `git add .`",
                fix="Add to .gitignore immediately",
                fix_cmd='echo ".env*\\n!.env.example" >> .gitignore && git status',
            ))

        if len(bulk_markers) > 5:
            findings.append(Finding(
                level="WARN", check="git_drift",
                title=f"{len(bulk_markers)} generated marker files accumulated",
                detail="These are stale consumption markers from automation — safe to delete",
                fix="Delete the accumulated markers",
                fix_cmd=f"git rm --cached {' '.join(bulk_markers[:3])}... (truncated)",
            ))

        if total > 50:
            findings.append(Finding(
                level="WARN", check="git_drift",
                title=f"Very large uncommitted changeset: {total} files",
                detail=f"{untracked} untracked + {modified} modified. "
                       f"Large diffs are hard to review and risky to commit in one shot.",
                fix="Commit in logical chunks, not one giant commit",
            ))
        elif total > 20:
            findings.append(Finding(
                level="INFO", check="git_drift",
                title=f"{total} uncommitted files ({untracked} untracked, {modified} modified)",
            ))

        status = _rollup(findings)
        return CheckResult("git_drift", label, status, findings)

    # ── Runner ────────────────────────────────────────────────────────────────

    CHECKS: List[Tuple[str, str]] = [
        ("settings",  "check_settings"),
        ("claude_md", "check_claude_md"),
        ("skills",    "check_skills"),
        ("memory",    "check_memory"),
        ("hygiene",   "check_project_hygiene"),
        ("mcp",       "check_mcp"),
        ("git_drift", "check_git_drift"),
    ]

    def run(self, only: Optional[str] = None) -> "HarnessEval":
        self.results = []
        for check_id, method_name in self.CHECKS:
            if only and check_id != only:
                continue
            result: CheckResult = getattr(self, method_name)()
            self.results.append(result)
        return self

    @property
    def score(self) -> int:
        fails = sum(1 for r in self.results for f in r.findings if f.level == "FAIL")
        warns = sum(1 for r in self.results for f in r.findings if f.level == "WARN")
        return max(0, 100 - fails * 20 - warns * 5)

    @property
    def grade(self) -> str:
        s = self.score
        if s >= 95: return "A+"
        if s >= 90: return "A"
        if s >= 80: return "B"
        if s >= 70: return "C"
        if s >= 60: return "D"
        return "F"

    def apply_fixes(self) -> List[str]:
        """Auto-apply findings that have a fix_fn. Returns titles of applied fixes."""
        applied: List[str] = []
        for result in self.results:
            for finding in result.findings:
                if finding.fix_fn:
                    try:
                        finding.fix_fn()
                        applied.append(finding.title)
                    except Exception:
                        pass  # non-fatal
        return applied


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _rollup(findings: List[Finding]) -> str:
    if any(f.level == "FAIL" for f in findings):
        return "FAIL"
    if any(f.level == "WARN" for f in findings):
        return "WARN"
    return "PASS"


def _fix_add_env_gitignore(gitignore: Path) -> None:
    existing = gitignore.read_text(encoding="utf-8") if gitignore.exists() else ""
    if ".env" not in existing:
        with open(gitignore, "a", encoding="utf-8") as fh:
            fh.write("\n# Environment / secrets\n.env\n.env.*\n!.env.example\n")


# ─── Terminal output ──────────────────────────────────────────────────────────

_STATUS_ICON: Dict[str, str] = {
    "PASS": f"{C.GREEN}✓{C.RESET}",
    "WARN": f"{C.YELLOW}⚠{C.RESET}",
    "FAIL": f"{C.RED}✗{C.RESET}",
    "SKIP": f"{C.DIM}·{C.RESET}",
}

_LEVEL_ICON: Dict[str, str] = {
    "PASS": f"{C.GREEN}✓{C.RESET}",
    "WARN": f"{C.YELLOW}⚠{C.RESET}",
    "FAIL": f"{C.RED}✗{C.RESET}",
    "INFO": f"{C.BLUE}ℹ{C.RESET}",
}


def _bar(score: int, width: int = 24) -> str:
    filled = round(score / 100 * width)
    bar    = "█" * filled + "░" * (width - filled)
    color  = C.GREEN if score >= 90 else C.YELLOW if score >= 70 else C.RED
    return f"{color}[{bar}]{C.RESET}"


def print_results(ev: HarnessEval, verbose: bool = False) -> None:
    width = 62
    print()
    print(f"{C.BOLD}{C.CYAN}  ╭{'─' * width}╮{C.RESET}")
    print(f"{C.BOLD}{C.CYAN}  │  ⚙  HARNESS EVAL  ·  Claude Code Health Check  v{VERSION}{'':>{width - 52}}│{C.RESET}")
    print(f"{C.BOLD}{C.CYAN}  ╰{'─' * width}╯{C.RESET}")
    print()
    print(f"  {C.DIM}Project:{C.RESET} {ev.project_dir}")
    print()

    # Per-check status line
    for result in ev.results:
        icon   = _STATUS_ICON.get(result.status, "?")
        lbl    = result.label.ljust(22)
        if result.status == "SKIP":
            detail = f"{C.DIM}{result.skipped_reason}{C.RESET}"
        elif result.status == "PASS":
            n_info = sum(1 for f in result.findings if f.level == "INFO")
            detail = f"{C.GREEN}Clean{C.RESET}" + (f" {C.DIM}({n_info} info){C.RESET}" if n_info else "")
        else:
            n_fail = sum(1 for f in result.findings if f.level == "FAIL")
            n_warn = sum(1 for f in result.findings if f.level == "WARN")
            parts  = []
            if n_fail: parts.append(f"{C.RED}{n_fail} fail{'s' if n_fail > 1 else ''}{C.RESET}")
            if n_warn: parts.append(f"{C.YELLOW}{n_warn} warning{'s' if n_warn > 1 else ''}{C.RESET}")
            detail = ", ".join(parts) or f"{C.DIM}info only{C.RESET}"
        print(f"  {icon} {C.BOLD}{lbl}{C.RESET}  {detail}")

    # Score bar
    score = ev.score
    grade = ev.grade
    gc    = C.GREEN if score >= 90 else C.YELLOW if score >= 70 else C.RED
    print()
    print(f"  {'─' * width}")
    print(f"  Health Score: {C.BOLD}{score}/100{C.RESET}  {_bar(score)}  "
          f"Grade: {gc}{C.BOLD}{grade}{C.RESET}")
    print(f"  {'─' * width}")
    print()

    # Findings
    fails = [(r, f) for r in ev.results for f in r.findings if f.level == "FAIL"]
    warns = [(r, f) for r in ev.results for f in r.findings if f.level == "WARN"]
    infos = [(r, f) for r in ev.results for f in r.findings if f.level == "INFO"]

    if fails:
        print(f"  {C.RED}{C.BOLD}FAILURES{C.RESET}")
        for _, finding in fails:
            print(f"  {_LEVEL_ICON['FAIL']} {C.BOLD}{finding.title}{C.RESET}")
            if finding.detail:
                print(f"     {C.DIM}{finding.detail}{C.RESET}")
            if finding.fix:
                print(f"     {C.BLUE}Fix:{C.RESET} {finding.fix}")
            if finding.fix_cmd:
                print(f"     {C.DIM}$ {finding.fix_cmd}{C.RESET}")
        print()

    if warns:
        print(f"  {C.YELLOW}{C.BOLD}WARNINGS{C.RESET}")
        for _, finding in warns:
            print(f"  {_LEVEL_ICON['WARN']} {C.BOLD}{finding.title}{C.RESET}")
            if finding.detail:
                print(f"     {C.DIM}{finding.detail}{C.RESET}")
            if finding.fix:
                print(f"     {C.BLUE}Fix:{C.RESET} {finding.fix}")
            if finding.fix_cmd:
                print(f"     {C.DIM}$ {finding.fix_cmd}{C.RESET}")
        print()

    if verbose and infos:
        print(f"  {C.BLUE}{C.BOLD}INFO{C.RESET}")
        for _, finding in infos:
            print(f"  {_LEVEL_ICON['INFO']} {finding.title}")
            if finding.detail:
                print(f"     {C.DIM}{finding.detail}{C.RESET}")
        print()

    if not fails and not warns:
        print(f"  {C.GREEN}{C.BOLD}✓ Your Claude Code setup is healthy.{C.RESET}\n")

    # Footer
    print(f"  {C.DIM}─────────────────────────────────────────────────────────────{C.RESET}")
    print(f"  {C.DIM}--fix     auto-apply safe fixes{C.RESET}")
    print(f"  {C.DIM}--report  save a shareable markdown report{C.RESET}")
    print(f"  {C.DIM}--json    machine-readable JSON output{C.RESET}")
    print()


# ─── Serializers ─────────────────────────────────────────────────────────────

def to_json_dict(ev: HarnessEval) -> dict:
    return {
        "version":   VERSION,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "project":   str(ev.project_dir),
        "score":     ev.score,
        "grade":     ev.grade,
        "summary": {
            "pass": sum(1 for r in ev.results if r.status == "PASS"),
            "warn": sum(1 for r in ev.results if r.status == "WARN"),
            "fail": sum(1 for r in ev.results if r.status == "FAIL"),
            "skip": sum(1 for r in ev.results if r.status == "SKIP"),
        },
        "checks": [
            {
                "name":           r.name,
                "label":          r.label,
                "status":         r.status,
                "skipped_reason": r.skipped_reason or None,
                "findings": [
                    {
                        "level":   f.level,
                        "title":   f.title,
                        "detail":  f.detail,
                        "fix":     f.fix,
                        "fix_cmd": f.fix_cmd or None,
                    }
                    for f in r.findings
                ],
            }
            for r in ev.results
        ],
    }


def write_report(ev: HarnessEval, path: Path) -> None:
    now   = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        "# Claude Code Harness Health Report",
        "",
        f"Generated: {now}  ",
        f"Project: `{ev.project_dir}`  ",
        f"Score: **{ev.score}/100** · Grade: **{ev.grade}**",
        "",
        "## Summary",
        "",
        "| Check | Status | Findings |",
        "|-------|--------|----------|",
    ]

    emoji = {"PASS": "✅", "WARN": "⚠️", "FAIL": "❌", "SKIP": "—"}
    for r in ev.results:
        n = len([f for f in r.findings if f.level in ("FAIL", "WARN")])
        count_str = f"{n} issue{'s' if n != 1 else ''}" if n else "—"
        lines.append(f"| {r.label} | {emoji.get(r.status, r.status)} {r.status} | {count_str} |")

    fails = [(r, f) for r in ev.results for f in r.findings if f.level == "FAIL"]
    warns = [(r, f) for r in ev.results for f in r.findings if f.level == "WARN"]

    if fails or warns:
        lines += ["", "## Findings", ""]

    if fails:
        lines.append("### ❌ Failures\n")
        for _, finding in fails:
            lines.append(f"**{finding.title}**  ")
            if finding.detail:
                lines.append(f"_{finding.detail}_  ")
            if finding.fix:
                lines.append(f"Fix: {finding.fix}")
            if finding.fix_cmd:
                lines += [f"```bash", finding.fix_cmd, "```"]
            lines.append("")

    if warns:
        lines.append("### ⚠️ Warnings\n")
        for _, finding in warns:
            lines.append(f"**{finding.title}**  ")
            if finding.detail:
                lines.append(f"_{finding.detail}_  ")
            if finding.fix:
                lines.append(f"Fix: {finding.fix}")
            if finding.fix_cmd:
                lines += [f"```bash", finding.fix_cmd, "```"]
            lines.append("")

    if not fails and not warns:
        lines += ["", "No issues found. Your Claude Code setup is healthy. ✅", ""]

    lines += [
        "---",
        f"_Generated by [harness-eval]({REPO}) v{VERSION}_",
    ]

    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nReport saved: {path.resolve()}\n")


# ─── CLI ─────────────────────────────────────────────────────────────────────

def main() -> int:
    parser = argparse.ArgumentParser(
        prog="harness_eval",
        description="Claude Code Harness Health Check",
        epilog=f"\n{REPO}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--json", action="store_true",
        help="Output structured JSON instead of terminal display",
    )
    parser.add_argument(
        "--fix", action="store_true",
        help="Auto-apply safe deterministic fixes",
    )
    parser.add_argument(
        "--report", metavar="PATH", nargs="?", const="HARNESS_REPORT.md",
        help="Save a markdown report (default filename: HARNESS_REPORT.md)",
    )
    parser.add_argument(
        "--check", metavar="NAME",
        choices=[c[0] for c in HarnessEval.CHECKS],
        help="Run only one check: " + "|".join(c[0] for c in HarnessEval.CHECKS),
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true",
        help="Include informational (INFO) findings in output",
    )
    parser.add_argument(
        "--dir", metavar="PATH", default=None,
        help="Project directory to evaluate (default: current directory)",
    )
    parser.add_argument(
        "--version", action="version", version=f"harness-eval {VERSION}",
    )

    args = parser.parse_args()

    project_dir = Path(args.dir).resolve() if args.dir else Path.cwd()
    ev = HarnessEval(project_dir=project_dir)

    # First pass
    ev.run(only=args.check)

    # Apply fixes if requested, then re-run for clean post-fix state
    if args.fix:
        applied = ev.apply_fixes()
        if applied:
            if not args.json:
                print(f"\n{C.GREEN}Auto-fixed {len(applied)} issue(s):{C.RESET}")
                for item in applied:
                    print(f"  ✓ {item}")
            ev.run(only=args.check)
        else:
            if not args.json:
                print(f"\n{C.DIM}No auto-fixable issues found.{C.RESET}\n")

    # Output
    if args.json:
        print(json.dumps(to_json_dict(ev), indent=2))
        return 0

    print_results(ev, verbose=args.verbose)

    if args.report:
        write_report(ev, Path(args.report))

    # Exit 1 if any failures — useful for CI
    return 1 if any(r.status == "FAIL" for r in ev.results) else 0


if __name__ == "__main__":
    sys.exit(main())
