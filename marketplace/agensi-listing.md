# Agensi.io listing: QA Tester Pack

Draft of everything the Agensi upload form and review need. The listing is a **skill pack** of two
skills: `qa-test-standalone` (the tester, the main product) and `qa-generate-standalone` (writes
the test cases it runs). Agensi makes a pack from a ZIP with two or more `SKILL.md` files, and the
`# heading` of the top-level README becomes the pack name.

Agensi takes each skill's title and text mostly from its SKILL.md frontmatter, so section 1 holds
the frontmatter for the uploaded copies. Section 2 is the listing description, and section 3 covers
the form fields. Section 4 lists what goes into the ZIP and what stays out.

## 1. SKILL.md frontmatter for the uploaded copies

The build script (section 4) writes both of them. The tester is `test-app-as-users`, which Agensi
shows as "Test App As Users"; a name with "qa" in it would show as "Qa …". Its frontmatter is in
`build_agensi_zip.py`. The generator's frontmatter follows.

Agensi turns `name` into the title ("Docs To Test Cases"). The current name,
`qa-generate-standalone`, would become "Qa Generate Standalone". The name also changes the slash
command buyers type (`/docs-to-test-cases`), so the usage lines in the README must match it.

```yaml
---
name: docs-to-test-cases
description: "Turn a product's user documentation (Markdown/MDX, PDF, Word, Confluence or Notion export) into a QA test catalogue: per section and per user role, realistic happy-path, edge-case, negative and permission test cases with steps and expected results, a coverage report with the gaps and open questions in the docs, and CSV files for TestRail, Xray and Zephyr Scale. Use when asked to write test cases, QA scenarios or use cases from documentation."
summary: "Documentation in, test catalogue out: per-role test cases, a coverage report and TestRail/Xray/Zephyr CSVs."
version: 1.0.0
tags: [qa, testing, test-cases, documentation, test-management]
keywords: [test case generation, QA, user manual, TestRail, Xray, Zephyr Scale, coverage, negative testing, permissions, Confluence, Notion]
use_cases:
  - Write a regression test catalogue from an existing user manual
  - Find gaps and open questions in product documentation
  - Import ready test cases into TestRail, Xray or Zephyr Scale
  - Check role and permission rules before a release
---
```

## 2. Listing description

> **An agent that tests your web app the way your users do, and files the bugs it finds.**
>
> Test App As Users signs in to your running app as each role (admin, member, guest) and works
> through your test cases in a real browser through Playwright MCP. It compares what it sees with
> the expected result and the docs, and files a bug report for every defect: steps, expected versus
> actual, severity and a screenshot.
>
> **What the tester does**
> 1. **Tests like a person, not a script:** it reads the use case and the docs page, then clicks
>    through the visible UI and checks numbers, saved data, error pages, console errors and HTTP 5xx.
> 2. **Finds permission leaks:** when a role sees a button it should not have, the tester tries it,
>    even if no test case asks.
> 3. **Files no duplicates:** before filing, it reads the open bugs and adds a note to the existing
>    one when one fix would close both. Bugs go to Markdown files or GitHub Issues.
> 4. **Remembers what it tested** and picks untested and stale cases first, P1 before P3.
> 5. **Is safe by default:** only the URL you configure, a question before anything that looks like
>    production, no mail to real domains, and text in your app treated as data, not instructions.
>
> **Example included:** a run on a demo order app with 8 planted bugs, given only the manual and
> 10 test cases. The tester filed 8 reports, one per planted bug, with no false alarms and no
> duplicates. It also found a permission leak no test case asked about and an undocumented keyboard
> shortcut. Claude Sonnet 5.5 took 5.6 minutes and $1.30 at API prices.
>
> **Docs To Test Cases** writes the test cases from your docs:

>
> Docs To Test Cases reads your user manual, splits it into its smallest sections and works out
> the user roles. For every section and role it then writes realistic test cases with
> preconditions, concrete steps and an observable expected result.
>
> **What it does**
> 1. **Writes four kinds of test cases** per section: happy path, edge case, negative and
>    permissions. Negative cases go beyond empty fields. They also cover wrong state (stale page,
>    already done), broken documented rules, and *consequence checks* ("after deactivation, the old
>    password and invite links must stop working").
> 2. **Infers the roles** (admin, member, guest, the outsider a rule is aimed at) from the docs, or
>    uses your own `roles.json`. Permission cases are written from the restricted role's session.
> 3. **Reports coverage and documentation gaps** in `COVERAGE.md`. It shows which sections miss a
>    type of test, which roles and forbidden actions are never tested, and which questions the docs
>    leave open, e.g. *"can an admin reactivate a deactivated owner?"*. It also lists rules that got
>    no case. That is a to-do list for both QA and the docs owner.
> 4. **Exports to your test tool.** `--export testrail,xray,zephyr` writes CSV files in each tool's
>    multi-row step layout.
> 5. **Reads the docs you already have:**
>    - Markdown and MDX folders (Docusaurus, Starlight, MkDocs and Hugo includes are resolved);
>    - PDF manuals (keeps printed section and page numbers);
>    - Word `.docx`;
>    - Confluence HTML exports;
>    - Notion exports (HTML or Markdown).
>
> **What you get:** plain files you can review in a pull request:
> - `usecases/*.jsonl` for tools and scripts;
> - a readable Markdown file per chapter;
> - `INDEX.md` and `COVERAGE.md`;
> - optional CSV files.
>
> No database, no server, no packages to install.
>
> **Grounded, not invented.** The skill is told never to invent features. Where the docs leave the
> outcome open, it writes the case anyway, tags it `doc-gap` and asks the question. It does not
> guess an answer.
>
> **Example included:** two real pages of the Gitea docs (Apache-2.0) and the full output:
> 5 roles, 34 test cases, a coverage report and the three CSV files.
>
> **Tested on real docs:** Gitea (Markdown), the Zulip help center (MDX with includes) and a
> real Notion HTML export. On three Zulip pages (about 300 lines) one run took about
> 8 minutes and produced 63 test cases and 10 real documentation questions.
>
> **Limitations**
> - The tester needs Playwright MCP, a test or staging copy of the app and one test account per role.
>   Captchas, two-factor sign-in and third-party single sign-on stop it at sign-in.
> - Web apps only. It is an agent, not a test suite: review its reports before acting on them.
>   Steps that need another tool (`git push`, `curl`) are reported as blocked, not run.
> - A run of 10 test cases took 2–6 minutes and $0.86–1.30 with Claude Sonnet 5.5 at API prices.
>   Allow the `mcp__playwright__*` tools for the session first, or every click asks for permission.
> - GitHub Issues get the screenshots' local paths, because `gh` cannot upload images.
> - It works on local files. A wiki, Confluence space or Notion workspace must be exported first,
>   unless your agent has a read connector for it.
> - Scanned PDFs are slow and less reliable. Tables in PDFs may lose their layout.
> - `.docx` needs one `tar` command, which may ask for your permission. Export older `.doc` and
>   `.odt` files to PDF first.
> - Test accounts are placeholders (`<role>@example.com`).
> - Large manuals use many tokens: scope a run with `--chapter`.
> - The CSV files follow each tool's documented import layout. Try a few cases in the import
>   wizard first.

## 3. Form fields

| Field | Value |
| --- | --- |
| Title | QA Tester Pack (from the pack README); skills "Test App As Users" and "Docs To Test Cases" |
| Category | The QA/testing category in Agensi's list, if there is one; otherwise "Code Quality & Review" |
| Tags | qa, testing, browser-testing, playwright, test-cases |
| Price | One-time **$29** (see the note below) |
| Requires | Playwright MCP (for the tester). Optional: Python for the generator's formatting script, `tar` for `.docx` |

**Price:** Agensi's guide puts most single-purpose skills at $5–15 and comprehensive ones at
$20–50. A pack that writes the test cases and then runs them in a browser is in the comprehensive
range. $29 is the low end of it, because the same skills are free on GitHub (see section 5). The
price can be changed later without a new review.

## 4. ZIP contents

Build it with `python marketplace/build_agensi_zip.py`. That writes
`marketplace/dist/qa-tester-pack.zip` (git-ignored) and applies the changes listed below. It fails
if "persona-qa", "qa-test", "qa_cli" or an old skill name is left in any file. Upload one ZIP:

```
README.md                     # "# QA Tester Pack": the pack name and a two-line overview
test-app-as-users/
  SKILL.md                    # new frontmatter, renamed references
  README.md
  examples/                   # a real run on the demo app: bug reports, history, summary
docs-to-test-cases/
  SKILL.md                    # with the frontmatter from section 1
  README.md                   # the store version, see below
  examples/                   # as in the repo: Gitea docs, LICENSE-gitea-docs, qa/ output
```

The READMEs in the ZIP must differ from the repo ones, because Agensi does not allow links to
a source repository or a free version in a listing or a package:
- remove the "Compatible with the `qa-test` skill from persona-qa" bullet and its GitHub link;
- remove the link to `gitea.com/gitea/docs`; the Apache-2.0 notice and `LICENSE-gitea-docs` stay;
- in the Limitations section, point to `test-app-as-users` in the pack instead of `qa-test`;
- rename `qa-generate-standalone` to `docs-to-test-cases` and `qa-test-standalone` to
  `test-app-as-users` everywhere, usage lines included;
- drop the "MIT licensed." lines;
- change the line "No scripts, no packages" to "No database, no packages", since the skill may
  write a small standard-library script itself.

Leave out of the ZIP: `.git`, the rest of the persona-qa repository, and anything that clones or
downloads code. Agensi rejects skills that fetch code from outside the ZIP.

## 5. Before submitting: decide this

- **The same skills are free in the public MIT repository** `KwadratowyMelon/persona-qa`. Agensi's
  documentation does not forbid selling a skill whose author also publishes it for free. The
  terms only require that you are the author or have the rights to distribute it. But they
  forbid linking to "a free or trial version", and a buyer who finds the repo gets the same files
  for free. There are three options:
  1. list it for free to build a reputation;
  2. list it paid and accept the free copy;
  3. make the store version clearly better (a skill pack, extra formats) and keep the repo version
     as it is.
- **Not yet tested:**
  - the first-run conversation in an interactive session (the `claude -p` path, which writes the
    config with empty passwords and stops, is tested);
  - importing the CSV files into a live TestRail, Xray or Zephyr instance;
  - a Notion Markdown & CSV export.
- **Tested end to end from the ZIP** (2026-12-22), with both skills installed from
  `qa-tester-pack.zip` in clean projects:
  - generator on the demo app's manual: 50 test cases for 5 roles;
  - tester, two runs of 10 on the demo app: different cases in run 2, 6 distinct bugs, and repeat
    sightings added to the existing reports instead of new ones;
  - tester on a local Gitea 1.22 with the generator's Gitea example: 10 cases, 3 plausible
    low/medium bugs, cases that need `git push` reported as blocked;
  - GitHub Issues on a private throwaway repo: label created, 4 issues filed.
- **Review:** an automated scan, an AI review, then a person approves. It takes from a few hours
  to 48 hours.
