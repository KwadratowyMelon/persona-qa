#!/usr/bin/env bash
# Persona-QA Autonomous Launcher (macOS / Linux / Git Bash)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_ROOT"

MODE="${1:-test}"
shift || true

if command -v python3 >/dev/null 2>&1; then
  PY_BIN="$(command -v python3)"
elif command -v python >/dev/null 2>&1; then
  PY_BIN="$(command -v python)"
else
  echo "[QA] ERROR: Python 3.10+ is required." >&2
  exit 1
fi

if ! command -v python >/dev/null 2>&1; then
  mkdir -p "$SCRIPT_DIR/local/bin"
  ln -sf "$PY_BIN" "$SCRIPT_DIR/local/bin/python"
  export PATH="$SCRIPT_DIR/local/bin:$PATH"
fi

case "$MODE" in
  query|sql|stats|roles)
    exec "$PY_BIN" "$SCRIPT_DIR/qa_cli.py" "$MODE" "$@"
    ;;
esac

if ! command -v npx >/dev/null 2>&1; then
  echo "[QA] ERROR: Node.js (npx) is required on PATH." >&2
  exit 1
fi

if ! command -v claude >/dev/null 2>&1; then
  echo "[QA] Installing Claude Code CLI via npm..."
  npm install -g @anthropic-ai/claude-code
fi

if [[ "$MODE" == "audit" && ! -f ".claude/skills/security-audit/SKILL.md" ]]; then
  npx -y skills add https://github.com/cloudflare/security-audit-skill --skill security-audit -a claude-code -y
fi

"$PY_BIN" "$SCRIPT_DIR/qa_cli.py" sync >/dev/null

if [[ "$MODE" == "setup" ]]; then
  echo "[QA] Setup complete and verified."
  exec "$PY_BIN" "$SCRIPT_DIR/qa_cli.py" stats
fi

HEADED="${HEADED:-0}"
RESET_DB=0
MODEL_ARGS=()
FORWARD_ARGS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --headed)   HEADED=1; shift ;;
    --reset-db) RESET_DB=1; shift ;;
    --model)    MODEL_ARGS=(--model "$2"); shift 2 ;;
    *)          FORWARD_ARGS+=("$1"); shift ;;
  esac
done

[[ "$HEADED" -eq 1 ]] && export QA_HEADED=1

if [[ "$MODE" == "test" ]]; then
  if [[ "$RESET_DB" -eq 1 ]]; then
    "$PY_BIN" "$SCRIPT_DIR/qa_cli.py" stack-ensure --reset-db
  else
    "$PY_BIN" "$SCRIPT_DIR/qa_cli.py" stack-ensure
  fi
fi

FORWARD_STR="${FORWARD_ARGS[*]:-}"
case "$MODE" in
  generate) PROMPT="/qa-generate ${FORWARD_STR}" ;;
  test)     PROMPT="/qa-test ${FORWARD_STR}" ;;
  audit)    PROMPT="/qa-audit ${FORWARD_STR}" ;;
  *)        echo "Usage: $0 {generate|test|audit|query|sql|stats|roles|setup} [--headed] [--reset-db] [args...]"; exit 1 ;;
esac

PROMPT="$(echo "$PROMPT" | sed 's/[[:space:]]*$//')"
echo "[QA] Launching Claude Code: $PROMPT"
# No --dangerously-skip-permissions: the agent reads wiki/manual text others can edit, so it only
# gets the tools each workflow needs; anything else is denied in -p mode.
ALLOWED=(Read Glob Grep "Edit(qa/**)" "Write(qa/**)" "Bash(python qa/qa_cli.py:*)" "Bash(python3 qa/qa_cli.py:*)" "Bash(mkdir:*)")
[[ "$MODE" == "test" ]] && ALLOWED+=(mcp__playwright)
[[ "$MODE" == "audit" ]] && ALLOWED+=("Bash(node:*)" "Bash(cp:*)" Task Agent)
exec claude -p "$PROMPT" --allowedTools "${ALLOWED[@]}" --mcp-config "$REPO_ROOT/.mcp.json" "${MODEL_ARGS[@]}"
