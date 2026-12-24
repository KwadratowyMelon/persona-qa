# Persona-QA

[![tests](https://github.com/KwadratowyMelon/persona-qa/actions/workflows/tests.yml/badge.svg)](https://github.com/KwadratowyMelon/persona-qa/actions/workflows/tests.yml)

**An AI agent that reads your manual, uses your web app the way its different users do, and files the bugs it finds.** It runs in Claude Code and drives a real browser through Playwright MCP.

![The agent signs in as an operator, enters an order of 5 × 20.00 with a 10% discount and expects a total of 90.00. The app shows 98.00, so the agent files a bug. It then notices that the operator can approve orders, which the manual does not allow, and files a second one.](benchmark/demo.gif)

*A real run on the demo app, shortened. This use case took the agent 1.2 minutes and cost $0.29 at API prices.*

## Does it work?

Measured on a demo app with 8 planted bugs, with Claude Sonnet 5.5:

| Use cases | Runs | Bugs found | False alarms | Cost per run |
|---|---|---|---|---|
| 5 everyday tasks | 1 | 6 of 8 | 0 | $0.85 |
| 5 everyday tasks + 5 with wrong input | 3 | **8 of 8, every time** | 0 | $0.89–1.48 |
| the same 10, on the app without bugs | 1 | none to find | 0 | $0.72 |

The agent saw neither the source code nor the list of bugs. This is one small app and five runs: see [how it was measured, and the limits](benchmark/README.md).

## What it does

- **`/qa-generate`** turns every section of your manual into use cases for different roles: everyday tasks, edge cases, wrong input and missing permissions.
- **`/qa-test`** picks use cases, signs in as the right role and works through the app. It looks for an existing issue before it files a bug (GitHub Issues, Azure DevOps or local Markdown), and adds features that your manual leaves out.
- **`/qa-audit`** reviews the source code for vulnerabilities and files the confirmed ones.

It needs no pip packages and no extra API key, only Claude Code, Python 3.10+ and Node.js.

---

## Architecture

```mermaid
flowchart TD
    M["User Manual / Docs\n(Local MD · GitHub Wiki · Azure DevOps Wiki)"] --> S1["Schema 1: /qa-generate\nSplit into atomic leaf sections\nInvent persona use cases"]
    S1 --> J["qa/usecases/*.jsonl + qa/usecases_md/*.md\n(Git-tracked, merge-friendly)"]
    J --> DB[("qa/local/usecases.db\n(Per-user SQLite + FTS5\nlocal last_tested cooldown)")]

    DB --> S2["Schema 2: /qa-test\nPick N random stale use cases\nLog in as role & drive Playwright MCP"]
    S2 -->|Defect / 500 / UX / Auth leak| BT["Deduplicated Bug Report\n(GitHub Issues · Azure Boards · Local MD)"]
    S2 -->|Undocumented live UI feature| M
    S2 -->|Record timestamp & result| DB

    CODE["Application Source Code"] --> S3["Schema 3: /qa-audit\nCloudflare security-audit\nMulti-pass + false-positive verifier"]
    S3 -->|Confirmed vulnerabilities| BT
    S3 -->|SARIF + Reports| SEC["qa/security/<timestamp>/"]
```

---

## Installation

### Option A — Via `npx skills` (Claude Code / compatible coding agents)

```bash
npx skills add https://github.com/KwadratowyMelon/persona-qa
```

Then open Claude Code inside any web app repository and run:

```text
/qa-init
```

`/qa-init` copies the zero-dependency `qa/` harness and `.mcp.json` into your repo, inspects your `docker-compose.yml` / `package.json` / auth roles / docs / git remote, and auto-generates `qa/qa.config.json` and `qa/roles.json`.

### Option B — Clone & one-line installer

```bash
git clone https://github.com/KwadratowyMelon/persona-qa.git
# macOS / Linux / Git Bash:
./persona-qa/install.sh /path/to/your-app
# Windows PowerShell:
.\persona-qa\install.ps1 -Target C:\path\to\your-app
```

Re-running the installer upgrades the harness. Any `qa/` file or same-named skill in `.claude/skills/` that differs from the bundled one is moved to `.persona-qa-backup/<timestamp>/` first, never deleted. `qa.config.json`, `roles.json` and `project-context.md` are always kept.

---

## Usage

Run either **interactively** inside `claude` via slash commands, or **headlessly** via the cross-platform launchers (`.\qa\run.ps1` on Windows, `./qa/run.sh` on macOS/Linux).

Everything is automatic except signing in to Azure (`az login`, device code, once) or GitHub (`gh auth login`). The launchers install a missing `az`/`gh` CLI (winget or Homebrew), start Docker Desktop and the app stack, and run Claude Code headless.

No run ever stops at a permission prompt, and none uses `--dangerously-skip-permissions`: the agent reads manual/wiki text other people can edit, so a planted instruction must not be able to run arbitrary commands. Instead `python qa/qa_cli.py install-claude-settings` (run by the installers and launchers) pre-approves exactly what the skills use in `.claude/settings.json`: `qa_cli.py`, `mkdir -p qa/...`, edits to `qa/roles.json` and the run files in `qa/local/`, and the Playwright MCP server. The launchers also pass these rules as `--allowedTools`, because headless Claude Code ignores a project's allow rules until the folder has been trusted interactively once. The settings file makes the interactive `/qa-*` commands prompt-free after Claude Code's one-time "trust this folder" question. If you copied `qa/` in some other way, run `python qa/qa_cli.py install-claude-settings` once yourself; until then every command asks first.

No test sends mail to a real person: before submitting a form that sends email, `/qa-test` runs `qa_cli.py mail-check`, which allows only the reserved test domains in `testing.safe_email_domains` (`example.com`, `.test`, …) unless you set `testing.mail_catcher` to `true` because the app's mail goes to a catcher such as Mailpit.

Upgrading from an older version keeps your local test history: `qa/local/usecases.db` gets the new columns on first use. To regenerate a chapter whose cases came from an older version, run `/qa-generate --chapter "<name>" --replace`. (`/qa-init`, which you run once, asks before it writes the config.)

What keeps planted text from becoming code:

- The agent cannot edit the harness it runs: not `qa_cli.py`, and not `qa.config.json`, whose `start_command` is a shell command. `manual-update` only writes Markdown pages of the manual.
- Playwright's `browser_run_code_unsafe` is denied, and its other tools can only save files under `qa/local/`.
- Only `/qa-audit` may run `node qa/security/...`, through its own `allowed-tools`, for as long as that skill is active.

This is not a sandbox. An audit runs scripts from a folder it can also write to, so audit only code you would run anyway. The browser can open any URL, so whatever the agent can read, including the passwords in `qa/roles.json`, could be sent out. Use throwaway accounts on a test environment, and a container or VM if you don't trust who writes the manual.

### 1. Schema 1 — Generate Persona Use Cases from Your Manual (`/qa-generate`)

Reads your manual (`docs/manual/*.md`, GitHub Wiki, or Azure DevOps Wiki), splits every chapter into its smallest leaf sections, maps roles from `qa/roles.json`, and generates `happy_path`, `edge_case`, `negative`, and `permissions` scenarios:

```bash
# macOS / Linux
./qa/run.sh generate
./qa/run.sh generate --chapter "Scheduling" --per-section 6

# Windows PowerShell
.\qa\run.ps1 generate
.\qa\run.ps1 generate -Chapter "Scheduling" -PerSection 6
```

### 2. Schema 2 — Autonomous Role-Playing Browser Testing (`/qa-test`)

Starts your app/Docker stack if stopped, picks `N` (default `5`) use cases in **random order** while skipping any tested in the last `7` days (stored per-teammate in gitignored `qa/local/usecases.db` so parallel testers never get binary git conflicts), logs in as that persona's account, and clicks through the live browser:

```bash
# Headless (default)
./qa/run.sh test
.\qa\run.ps1 test -Count 8 -Role operator

# Watch live in a visible browser window
./qa/run.sh test --headed --chapter "Orders"
.\qa\run.ps1 test -Headed -Id UC-AUTH-001 -Days 0
```

**Android app instead of a web app:** set `android.serial` (shown by `adb devices`) and `android.package` in `qa/qa.config.json`; `python qa/qa_cli.py android-launch` then restarts the app and lists its first screen, and `/qa-test` uses that app instead of a browser. It taps, types, swipes and takes screenshots with the `android-*` commands of `qa_cli.py` (`--help` lists them), which touch only that device and, once the app is open, do nothing while a permission dialog, the lock screen or another app is in front; a use case that leads there ends as `blocked`. You unlock the phone and keep it awake ("Stay awake" in its developer options), silence its notifications (one could slide under a tap), grant permissions and prepare accounts and test data; it types only ASCII text, saves no regression tests, and does not cover iOS, starting an emulator or signing in by e-mail link. Use a release-type build: a development build can start in its own launcher, as Expo's does, and draws a floating button over the app's icons. If you only have a development build, set `android.start_url`.

During every run, Schema 2 automatically:
1. **Deduplicates & files bugs**: searches open issues/work-items by title similarity and `uc:<ID>` tag — comments with fresh reproduction evidence if already open, or opens a new bug with steps, actual vs. expected, and screenshots (uploaded as attachments on Azure DevOps; listed as local file paths on GitHub and local Markdown, since `gh` cannot upload images). Only issues carrying the first `tracker.default_labels` label (default `qa-ai`) are duplicate candidates, so QA-AI never comments on human-filed bugs. If a similar bug is already open, or another bug of the same use case, nothing is filed until the agent has decided whether it is the same defect.
2. **Back-fills missing manual sections**: when it discovers a live UI feature not mentioned in the manual, it appends an `Added by QA-AI` block (with screenshot) directly to the matching manual/wiki page.
3. **Updates `last_tested`**: writes run history to `qa/local/usecases.db` and refreshes `qa/local/STATUS.md`.
4. **Saves a regression test for every pass** (when `testing.generated_tests.dir` is set): the agent describes the path it took as JSON steps, `qa_cli.py save-test` renders them into a Playwright test with fixed templates and runs it once, and keeps it only if it passes. The agent never writes the JavaScript itself, so it cannot plant code in a test it then runs. A later passing run of the same use case replaces the file, so move a test out of that folder before you edit it.

### 3. Schema 3 — Source-Code Security Audit (`/qa-audit`)

Wraps [Cloudflare's `security-audit` skill](https://github.com/cloudflare/security-audit-skill) (unit review, adversarial second-check false-positive filter, cross-unit pass, SARIF export) and publishes confirmed vulnerabilities to your tracker. Findings the second check left `unclear` are only listed for you to decide. On a public GitHub repository nothing is filed unless you allow it, because an issue would describe the attack to everyone:

```bash
./qa/run.sh audit
./qa/run.sh audit diff
./qa/run.sh audit unit src/api

# Windows PowerShell
.\qa\run.ps1 audit
.\qa\run.ps1 audit -AuditMode unit -Scope "src/api"
```

---

## Searching Hundreds of Use Cases (FTS5 + SQL)

Shared definitions live in git (`qa/usecases/*.jsonl` + readable `qa/usecases_md/*.md`), indexed locally in SQLite **FTS5**:

```bash
# Full-text + structured filters
./qa/run.sh query --search "confirmation modal" --type negative
./qa/run.sh query --role operator --priority P1
./qa/run.sh query --status stale --stale-days 7

# Arbitrary read-only SQL queries
./qa/run.sh sql "SELECT role, COUNT(*) AS total, SUM(last_tested IS NOT NULL) AS tested FROM use_cases GROUP BY role ORDER BY total DESC"

# Coverage summary
./qa/run.sh stats
./qa/run.sh roles
```

---

## Configuration (`qa/qa.config.json`)

Pluggable providers for **any** stack:

| Setting | Supported Values | Description |
| --- | --- | --- |
| `manual.provider` | `"local"` · `"github-wiki"` · `"azure-wiki"` | Where Schema 1 reads docs and Schema 2 appends `Added by QA-AI` notes |
| `tracker.provider` | `"github"` · `"azure-devops"` · `"local"` | Where Schema 2 & Schema 3 deduplicate and publish bugs/vulnerabilities |
| `app.base_url` | e.g. `"http://localhost:3000"` | Target web application URL |
| `app.start_command` | e.g. `"docker compose up -d"` · `"npm run dev"` | Run in the background by `stack-ensure` when healthchecks are down (output: `qa/local/stack.log`) |
| `app.startup_timeout_sec` | Default `300` | How long `start_command` may take, and then how long the app may take to answer. Raise it if the first image build is slow |
| `app.test_id_attribute` | `"data-testid"` · `"data-test"` · `"data-cy"` | Forwarded automatically to `@playwright/mcp` |
| `android.serial`, `android.package` | e.g. `"emulator-5554"`, `"com.example.app"` | When set, `/qa-test` uses this Android app on this device, not a browser. Point `app.healthcheck_urls` at the app's server, or empty it and `app.base_url` if there is none |
| `android.start_url` | e.g. `"exp+my-app://expo-development-client/?url=http%3A%2F%2F127.0.0.1%3A8081"` | Only for a development build that starts in its own launcher: the link that opens the app itself. `android-launch` opens it in `android.package` and nowhere else |
| `testing.cooldown_days` | Default `7` | Days before a recently tested use case re-enters the random pool |
| `testing.generated_tests` | `dir` (empty: off), `run_cwd`, `run_command`, `imports`, `login` | Where passing runs are saved as Playwright tests and how they are run. `login` is a JS line with `{path}` and `{username}`, e.g. `await login(page, {path}, {username});` from your own helper; without it a test starts at `{path}` signed out |
| `security_audit.allow_public_issues` | Default `false` | `vuln-report` refuses to file vulnerabilities as issues of a public GitHub repository unless this is `true` |

---

## Development

```bash
python tests/test_qa_cli.py   # stdlib-only regression checks for qa_cli.py
```

CI runs them on Linux and Windows, and installs the harness into an empty project with each installer.

The Playwright MCP version is pinned in `qa/mcp-playwright.cjs`. Set `QA_PLAYWRIGHT_MCP_VERSION` to try another one.

[`benchmark/`](benchmark/README.md) has the demo app with planted bugs, and the script that measures `/qa-test` on it.

---

## License

[MIT](./LICENSE)
