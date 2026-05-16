#!/usr/bin/env bash
# install.sh — harness-eval installer
# Usage: bash <(curl -sSL https://raw.githubusercontent.com/egowlandouroai/claude-harness-eval/main/install.sh)

set -euo pipefail

REPO="https://github.com/egowlandouroai/claude-harness-eval"
INSTALL_DIR="$HOME/.claude/skills/harness-eval"

# ─── Colors ───────────────────────────────────────────────────────────────────

if [[ -t 1 ]]; then
  GREEN="\033[92m"; YELLOW="\033[93m"; CYAN="\033[96m"; BOLD="\033[1m"; RESET="\033[0m"
else
  GREEN=""; YELLOW=""; CYAN=""; BOLD=""; RESET=""
fi

echo -e "${CYAN}${BOLD}"
echo "  ╭──────────────────────────────────────────────╮"
echo "  │  ⚙  harness-eval installer                   │"
echo "  ╰──────────────────────────────────────────────╯"
echo -e "${RESET}"

# ─── Python check ─────────────────────────────────────────────────────────────

if ! command -v python3 &>/dev/null; then
  echo -e "${YELLOW}⚠ python3 not found — install Python 3.8+ first${RESET}"
  exit 1
fi

PY_VERSION=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
PY_MAJOR=$(echo "$PY_VERSION" | cut -d. -f1)
PY_MINOR=$(echo "$PY_VERSION" | cut -d. -f2)

if [[ "$PY_MAJOR" -lt 3 ]] || [[ "$PY_MAJOR" -eq 3 && "$PY_MINOR" -lt 8 ]]; then
  echo -e "${YELLOW}⚠ Python $PY_VERSION detected. harness-eval requires Python 3.8+${RESET}"
  exit 1
fi

echo -e "  Python $PY_VERSION ${GREEN}✓${RESET}"

# ─── Install ──────────────────────────────────────────────────────────────────

if [[ -d "$INSTALL_DIR/.git" ]]; then
  echo -e "  Updating existing install..."
  git -C "$INSTALL_DIR" pull --ff-only --quiet
  echo -e "  Updated ${GREEN}✓${RESET}"
elif [[ -d "$INSTALL_DIR" ]]; then
  echo -e "${YELLOW}  $INSTALL_DIR exists but is not a git repo — skipping (already installed?)${RESET}"
else
  echo -e "  Cloning to $INSTALL_DIR ..."
  git clone --quiet "$REPO" "$INSTALL_DIR"
  echo -e "  Installed ${GREEN}✓${RESET}"
fi

# ─── Smoke test ───────────────────────────────────────────────────────────────

if python3 "$INSTALL_DIR/scripts/harness_eval.py" --version &>/dev/null; then
  VERSION=$(python3 "$INSTALL_DIR/scripts/harness_eval.py" --version 2>&1 | head -1)
  echo -e "  Smoke test passed ${GREEN}✓${RESET}  ($VERSION)"
else
  echo -e "${YELLOW}  Smoke test failed — check $INSTALL_DIR/scripts/harness_eval.py${RESET}"
  exit 1
fi

# ─── Done ─────────────────────────────────────────────────────────────────────

echo ""
echo -e "${GREEN}${BOLD}  harness-eval is ready.${RESET}"
echo ""
echo -e "  Run a check now:"
echo -e "  ${CYAN}python3 ~/.claude/skills/harness-eval/scripts/harness_eval.py${RESET}"
echo ""
echo -e "  Or in Claude Code:  ${CYAN}/harness-eval${RESET}"
echo ""