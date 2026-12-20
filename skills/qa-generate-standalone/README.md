# QA Use-Case Generator from Documentation

Point your agent at a product manual and get a ready test catalogue: for every smallest section
of the docs and every user role, realistic **happy-path, edge-case, negative and permission**
scenarios with preconditions, concrete steps and an observable expected result.

- **Reads the docs you have.** Markdown/MDX folders (Docusaurus, Starlight, MkDocs and Hugo includes resolved), PDF manuals (keeps printed section numbers
  and page numbers), Word `.docx`, Confluence and Notion exports, and live Confluence/Notion pages
  if your agent has a connector for them.
- **Zero setup.** One `SKILL.md`. No database, no scripts, no packages, no pre-approved permissions.
- **Coverage report.** `COVERAGE.md` shows which sections lack a happy-path, edge, negative or
  permission case, which roles are never tested, which forbidden actions no case checks, the
  questions your docs leave open, and the rules that got no case: a to-do list for QA and docs.
- **Roles included.** Uses your `qa/roles.json`, or infers the roles from the docs and writes one.
- **Plain files out.** `qa/usecases/<chapter>.jsonl` (machine-readable) and
  `qa/usecases_md/<chapter>.md` + `INDEX.md` + `COVERAGE.md` (human-readable, reviewable in a PR).
- **Imports into your test tool.** `--export testrail,xray,zephyr` adds ready CSV files for
  TestRail, Xray (Jira) and Zephyr Scale, one step per row with the expected result on the last step.
- **Compatible** with the `qa-test` skill from [persona-qa](https://github.com/KwadratowyMelon/persona-qa),
  which runs the cases in a browser.

## Usage

```
/qa-generate-standalone docs/manual
/qa-generate-standalone manuals/admin-guide.pdf
/qa-generate-standalone exports/confluence-space/
/qa-generate-standalone docs/manual --export testrail,xray
/qa-generate-standalone docs/manual --chapter "Invoices" --per-section 4
```

## Example (real documentation)

Input: two real pages of the [Gitea](https://gitea.com/gitea/docs) user docs (Apache-2.0),
[Protected tags](examples/docs/usage/access-control/protected-tags.md) and
[Blocking a user](examples/docs/usage/access-control/blocking-users.md), with no roles file.

Output, in [`examples/qa/`](examples/qa/):
- [`roles.json`](examples/qa/roles.json): five roles inferred from the docs (repository owner,
  collaborator, organization owner, site admin, outside user).
- 33 use cases across 6 sections, as [JSONL](examples/qa/usecases/protected-tags.jsonl) and
  [Markdown](examples/qa/usecases_md/protected-tags.md). One of them:

  > **UC-PROTECTED-TAGS-006 — Regex rule protects semantic-version tags only** (repo-owner, happy_path, P1)
  > 1. Add the rule `/\Av\d+\.\d+\.\d+\z/` allowing only yourself.
  > 2. As collaborator push `v2.1.0`, then `v2.1`, then `v2.1.0-rc1`.
  >
  > **Expected**: only `v2.1.0` is rejected; the anchored regex does not match the other two.

- CSV exports of the same 33 cases for [TestRail](examples/qa/export/testrail.csv),
  [Xray](examples/qa/export/xray.csv) and [Zephyr Scale](examples/qa/export/zephyr.csv).
- [`COVERAGE.md`](examples/qa/usecases_md/COVERAGE.md). The first pass wrote 15 cases; the report
  showed what was missing:

  | # | Section | happy | edge | negative | permissions |
  | --- | --- | --- | --- | --- | --- |
  | 1.1 | Setting up protected tags | 1 | 2 | **0** | 2 |
  | 2.1 | When you block a user | **0** | 2 | **0** | **0** |

  plus three forbidden actions no case checked (e.g. *an outside user pushing a tag*) and listed
  rules with no case. A second pass filled every gap: now all 6 sections have all four types and
  only the **questions the docs leave open** remain, e.g. *"Does a rule with empty allowed users
  also block the repository owner?"* and *"Does unblocking restore removed stars?"*.

## Limitations

- Works on local files: a wiki, Confluence space or Notion workspace must be cloned or exported
  first, unless your agent already has a read connector for it.
- PDFs must contain text: scanned pages are read as images, which is slower and less reliable.
  Tables in PDFs may lose their layout.
- `.docx` needs one `tar` command, which may ask for your permission. Older `.doc`, `.odt` and
  `.pages`: export to PDF first.
- Use cases are only as good as the docs: undocumented features get no cases, and the agent
  is told not to invent them. Review before relying on them.
- CSV exports follow each tool's documented multi-row step layout, but were not imported into a
  live TestRail/Jira instance; map the columns in the import wizard and try a few cases first.
- Generates cases; it does not run them. Use `qa-test` or your own runner for that.
- Large manuals take many tokens; scope with `--chapter`.
- Test accounts are placeholders (`<role>@example.com`); map them to your own test users.

MIT licensed. Example docs © Gitea authors, Apache-2.0 ([license](examples/docs/LICENSE-gitea-docs)).
