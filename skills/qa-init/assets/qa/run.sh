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

# Missing tracker CLIs are installed silently; the only thing left to a human is signing in.
install_cli() {  # <cmd> <brew formula> <winget id>
  command -v "$1" >/dev/null 2>&1 && return 0
  echo "[QA] Installing $1..."
  if command -v brew >/dev/null 2>&1; then brew install "$2"
  elif command -v winget >/dev/null 2>&1; then winget install -e --id "$3" --silent --accept-package-agreements --accept-source-agreements
  fi
  command -v "$1" >/dev/null 2>&1 || { echo "[QA] ERROR: could not install $1; install it manually." >&2; exit 1; }
}

PROVIDERS="$("$PY_BIN" -c 'import json,sys; c=json.load(open(sys.argv[1], encoding="utf-8-sig")); print(c.get("tracker",{}).get("provider","local"), c.get("manual",{}).get("provider","local"))' "$SCRIPT_DIR/qa.config.json" 2>/dev/null || echo "local local")"
if [[ " $PROVIDERS " == *" github "* || " $PROVIDERS " == *" github-wiki "* ]]; then
  install_cli gh gh GitHub.cli
  gh auth status >/dev/null 2>&1 || gh auth login
fi
if [[ ( " $PROVIDERS " == *" azure-devops "* || " $PROVIDERS " == *" azure-wiki "* ) && -z "${AZURE_DEVOPS_EXT_PAT:-}${ADO_PAT:-}" ]]; then
  install_cli az azure-cli Microsoft.AzureCLI
  az account get-access-token --resource 499b84ac-1321-427f-aa17-267ca6975798 -o none >/dev/null 2>&1 \
    || az login --use-device-code --allow-no-subscriptions -o none
fi

"$PY_BIN" "$SCRIPT_DIR/qa_cli.py" sync >/dev/null
"$PY_BIN" "$SCRIPT_DIR/qa_cli.py" install-claude-settings >/dev/null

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

case "$MODE" in
  generate|test|audit) PROMPT="/qa-$MODE" ;;
  *)        echo "Usage: $0 {generate|test|audit|query|sql|stats|roles|setup} [--headed] [--reset-db] [args...]"; exit 1 ;;
esac

for a in ${FORWARD_ARGS[@]+"${FORWARD_ARGS[@]}"}; do
  [[ "$a" == *[[:space:]]* ]] && a="'$a'"
  PROMPT+=" $a"
done
echo "[QA] Launching Claude Code: $PROMPT"
# No --dangerously-skip-permissions: the agent reads wiki/manual text others can edit. The same rules as in
# .claude/settings.json go on the command line too: headless Claude ignores a project's allow rules until the
# folder has been trusted interactively once, which a fresh checkout or worktree never has.
ALLOWED=()
while IFS= read -r rule; do ALLOWED+=("${rule%$'\r'}"); done < <("$PY_BIN" "$SCRIPT_DIR/qa_cli.py" claude-allow)
DENIED=()
while IFS= read -r rule; do DENIED+=("${rule%$'\r'}"); done < <("$PY_BIN" "$SCRIPT_DIR/qa_cli.py" claude-deny)
# Git Bash would rewrite a leading "/qa-test" into "C:/Program Files/Git/qa-test", which is no slash command.
export MSYS2_ARG_CONV_EXCL="/qa-"
# ${arr[@]+...}: macOS bash 3.2 treats an empty array as unbound under set -u.
exec claude -p "$PROMPT" --allowedTools "${ALLOWED[@]}" --disallowedTools "${DENIED[@]}" --mcp-config "$REPO_ROOT/.mcp.json" --strict-mcp-config ${MODEL_ARGS[@]+"${MODEL_ARGS[@]}"}
