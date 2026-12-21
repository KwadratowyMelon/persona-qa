# Agensi.io listing: qa-generate-standalone

Draft of everything the Agensi upload form and review need. Agensi takes the listing title and
text mostly from the SKILL.md frontmatter, so section 1 is the frontmatter to put in the uploaded
copy. Section 2 is the listing description, and section 3 covers the form fields. Section 4
lists what to put in the ZIP and what to leave out.

## 1. SKILL.md frontmatter for the uploaded copy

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

> **Point your agent at your product docs and get a test catalogue you can import.**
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
> - It works on local files. A wiki, Confluence space or Notion workspace must be exported first,
>   unless your agent has a read connector for it.
> - Scanned PDFs are slow and less reliable. Tables in PDFs may lose their layout.
> - `.docx` needs one `tar` command, which may ask for your permission. Export older `.doc` and
>   `.odt` files to PDF first.
> - It writes test cases; it does not run them.
> - Test accounts are placeholders (`<role>@example.com`).
> - Large manuals use many tokens: scope a run with `--chapter`.
> - The CSV files follow each tool's documented import layout. Try a few cases in the import
>   wizard first.

## 3. Form fields

| Field | Value |
| --- | --- |
| Title | Docs To Test Cases (from `name`) |
| Category | The QA/testing category in Agensi's list, if there is one; otherwise "Code Quality & Review" |
| Tags | qa, testing, test-cases, documentation, test-management |
| Price | One-time **$15** (see the note below) |
| Requires | Nothing. Optional: Python for the formatting script, `tar` for `.docx` |

**Price:** Agensi's guide puts most single-purpose skills at $5–15 and comprehensive ones at
$20–50. This skill is in the comprehensive range: it needs several formats, a coverage report and
CSV export, and it was tested on real docs. $15 is a cautious start, because the same skill is
free on GitHub (see section 5). The price can be changed later without a new review.

## 4. ZIP contents

Build it with `python marketplace/build_agensi_zip.py`. That writes
`marketplace/dist/docs-to-test-cases.zip` (git-ignored), applies the changes listed below and
fails if "persona-qa", "qa-test" or the old name is left in any file. Upload one ZIP:

```
docs-to-test-cases/
  SKILL.md                    # with the frontmatter from section 1
  README.md                   # the store version, see below
  examples/                   # as in the repo: Gitea docs, LICENSE-gitea-docs, qa/ output
```

The README in the ZIP must differ from the repo README, because Agensi does not allow links to
a source repository or a free version in a listing or a package:
- remove the "Compatible with the `qa-test` skill from persona-qa" bullet and its GitHub link;
- remove the link to `gitea.com/gitea/docs`; the Apache-2.0 notice and `LICENSE-gitea-docs` stay;
- in the Limitations section, replace "Use `qa-test` or your own runner" with "Use your own runner
  or test tool";
- change the usage lines from `/qa-generate-standalone` to `/docs-to-test-cases`;
- change the line "No scripts, no packages" to "No database, no packages", since the skill may
  write a small standard-library script itself.

Leave out of the ZIP: `.git`, the rest of the persona-qa repository, and anything that clones or
downloads code. Agensi rejects skills that fetch code from outside the ZIP.

## 5. Before submitting: decide this

- **The same skill is free in the public MIT repository** `KwadratowyMelon/persona-qa`. Agensi's
  documentation does not forbid selling a skill whose author also publishes it for free. The
  terms only require that you are the author or have the rights to distribute it. But they
  forbid linking to "a free or trial version", and a buyer who finds the repo gets the same files
  for free. There are three options:
  1. list it for free to build a reputation;
  2. list it paid and accept the free copy;
  3. make the store version clearly better (a skill pack, extra formats) and keep the repo version
     as it is.
- **Not yet tested:**
  - importing the CSV files into a live TestRail, Xray or Zephyr instance;
  - a Notion Markdown & CSV export.
- **Review:** an automated scan, an AI review, then a person approves. It takes from a few hours
  to 48 hours.
