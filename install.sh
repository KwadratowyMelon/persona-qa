#!/usr/bin/env bash
# Install Persona-QA into a target project directory (macOS / Linux / Git Bash)
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET="${1:-$(pwd)}"
mkdir -p "$TARGET/qa" "$TARGET/.claude/skills"

for f in "$SRC_DIR/skills/qa-init/assets/qa/"*; do
  bn="$(basename "$f")"
  dest="$TARGET/qa/$bn"
  if [[ -f "$dest" && ( "$bn" == "qa.config.json" || "$bn" == "roles.json" || "$bn" == "project-context.md" ) ]]; then
    echo "  Keeping existing qa/$bn"
  else
    cp "$f" "$dest"
  fi
done
chmod +x "$TARGET/qa/run.sh" "$TARGET/qa/qa_cli.py" "$TARGET/qa/mcp-playwright.cjs" 2>/dev/null || true

[[ ! -f "$TARGET/.mcp.json" ]] && cp "$SRC_DIR/skills/qa-init/assets/mcp.json" "$TARGET/.mcp.json"

for s in "$SRC_DIR/skills/"*; do
  sn="$(basename "$s")"
  rm -rf "$TARGET/.claude/skills/$sn"
  cp -R "$s" "$TARGET/.claude/skills/$sn"
done

GI="$TARGET/.gitignore"
touch "$GI"
grep -q "qa/local" "$GI"    || printf "\n# Persona-QA local state\n/qa/local/\n" >> "$GI"
grep -q "qa/security" "$GI" || printf "/qa/security/\n" >> "$GI"

echo "[Persona-QA] Installed into $TARGET! Open Claude Code and run /qa-init (or ./qa/run.sh setup)."
