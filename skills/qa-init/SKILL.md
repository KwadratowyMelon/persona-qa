---
name: qa-init
description: "Bootstrap Persona-QA in any web application repository: copy the QA CLI, SQLite FTS5 store, and Playwright MCP harness, inspect the project's stack/roles/docs/git remote, and auto-configure qa/qa.config.json, qa/roles.json, and qa/project-context.md."
---

# Persona-QA Onboarding (`/qa-init`)

Initialize the **Persona-QA** harness inside the current project repository.

Optional arguments (`$ARGUMENTS`):
- Path to user manual / documentation folder or wiki preference (e.g. `docs/`, `github-wiki`, `azure-wiki`)
- Issue tracker preference (`github`, `azure-devops`, or `local`)

## Step-by-step Execution

1. **Copy the bundled harness into the target repository (if not already present):**
   Locate this skill's `assets/` directory (next to this `SKILL.md`):
   - Copy `assets/qa/*` (`qa_cli.py`, `mcp-playwright.cjs`, `run.ps1`, `run.sh`, `qa.config.json`, `roles.json`, `project-context.md`) into `<repo>/qa/` without overwriting customized `qa.config.json` or `roles.json` unless requested.
   - Merge or create `<repo>/.mcp.json` from `assets/mcp.json` so the `playwright` MCP server points to `node qa/mcp-playwright.cjs`.
   - Ensure `<repo>/.gitignore` ignores `/qa/local/` and `/qa/security/`.
   - Run `python qa/qa_cli.py install-claude-settings` so every QA workflow runs without permission prompts (pre-approves only the commands the skills use, and the `playwright` MCP server).

2. **Inspect the target repository automatically:**
   - **App URL & stack startup**: inspect `docker-compose.yml`, `package.json`, `playwright.config.*`, or `README.md` to detect `base_url`, backend `healthcheck_urls`, `start_command`, and `test_id_attribute` (`data-testid`, `data-test`, `data-cy`, etc.). Set `auto_start_docker` to `false` when `start_command` does not use Docker. `reset_command` must exit when it is done.
   - **Roles & seed accounts**: inspect auth models, seed scripts, fixtures, or E2E helpers to extract real user roles, test credentials, allowed actions, and forbidden actions, and populate `qa/roles.json`.
   - **Documentation / User Manual**: detect `docs/`, user manual `.md` files, GitHub Wiki, or Azure DevOps Wiki (if only a PDF/DOCX manual is provided, convert it into clean per-chapter Markdown files under `docs/manual/` first!).
   - **Issue tracker**: detect `origin` git remote (`github.com/<owner>/<repo>` -> `tracker.provider = "github"`, `dev.azure.com/<org>/<project>` -> `tracker.provider = "azure-devops"`, otherwise `"local"`).

3. **Write tailored `qa/qa.config.json`, `qa/roles.json`, and `qa/project-context.md`:**
   Fill in concrete URLs, commands, roles, login flow notes, and known benign dev-console warnings.

4. **Verify setup:**
   Run `python qa/qa_cli.py sync` and `python qa/qa_cli.py stats`, then summarize the detected configuration and show the user how to run `/qa-generate`, `/qa-test`, and `/qa-audit`.
