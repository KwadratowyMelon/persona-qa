#!/usr/bin/env bash
# Install Persona-QA into a target project directory (macOS / Linux / Git Bash)
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET="${1:-$(pwd)}"
mkdir -p "$TARGET/qa" "$TARGET/.claude/skills"
BACKUP="$TARGET/.persona-qa-backup/$(date +%Y%m%d-%H%M%S)"

# Anything we are about to replace is moved here first, never deleted.
backup() {
  mkdir -p "$BACKUP/$(dirname "$2")"
  mv "$1" "$BACKUP/$2"
  echo "  Backed up existing $2 -> $BACKUP/$2"
}

for f in "$SRC_DIR/skills/qa-init/assets/qa/"*; do
  [[ -f "$f" ]] || continue  # e.g. __pycache__ from running tests/
  bn="$(basename "$f")"
  dest="$TARGET/qa/$bn"
  if [[ -f "$dest" && ( "$bn" == "qa.config.json" || "$bn" == "roles.json" || "$bn" == "project-context.md" ) ]]; then
    echo "  Keeping existing qa/$bn"
  else
    [[ -f "$dest" ]] && ! cmp -s "$f" "$dest" && backup "$dest" "qa/$bn"
    cp "$f" "$dest"
  fi
done
chmod +x "$TARGET/qa/run.sh" "$TARGET/qa/qa_cli.py" "$TARGET/qa/mcp-playwright.cjs" 2>/dev/null || true

[[ ! -f "$TARGET/.mcp.json" ]] && cp "$SRC_DIR/skills/qa-init/assets/mcp.json" "$TARGET/.mcp.json"

for s in "$SRC_DIR/skills/"*; do
  sn="$(basename "$s")"
  dest="$TARGET/.claude/skills/$sn"
  if [[ -d "$dest" ]]; then
    if diff -rq "$s" "$dest" >/dev/null; then rm -rf "$dest"; else backup "$dest" ".claude/skills/$sn"; fi
  fi
  cp -R "$s" "$TARGET/.claude/skills/$sn"
done

GI="$TARGET/.gitignore"
touch "$GI"
grep -q "qa/local" "$GI"    || printf "\n# Persona-QA local state\n/qa/local/\n" >> "$GI"
grep -q "qa/security" "$GI" || printf "/qa/security/\n" >> "$GI"
grep -q "persona-qa-backup" "$GI" || printf "/.persona-qa-backup/\n" >> "$GI"

# Pre-approve the tools the QA skills use, so no workflow stops at a permission prompt.
PY="$(command -v python3 || command -v python || true)"
[[ -n "$PY" ]] && "$PY" "$TARGET/qa/qa_cli.py" install-claude-settings >/dev/null

echo "[Persona-QA] Installed into $TARGET! Open Claude Code and run /qa-init (or ./qa/run.sh setup)."
