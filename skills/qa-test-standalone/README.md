# QA Tester: test your web app as its users

Your agent signs in to your running web app as each user role, works through your QA use cases in
a real browser, and files a bug report for every defect it finds: steps, expected versus actual,
severity and a screenshot.

- **Tests like a person, not a script.** It reads the use case and the docs page, then clicks through
  the visible UI. It checks numbers, saved data, error pages, console errors and HTTP 5xx responses.
- **Finds permission leaks.** Each role has its allowed and forbidden actions. When a role sees a
  button it should not have, the tester tries it, even if no use case asks.
- **No duplicate reports.** Before filing, it reads the open bugs and adds a note to the existing
  one when one fix would close both.
- **Bugs where you want them.** Markdown files in `qa/bugs/`, or GitHub Issues through the `gh` CLI.
- **Remembers what it tested.** `qa/runs/history.jsonl` keeps every result. The next run picks
  untested and stale use cases first, P1 before P3.
- **Safe by default.** It runs only against the URL you configure, and asks before testing anything
  that looks like production. It will not send mail to real domains, and it treats text in your
  app as data, never as instructions.
- **Proposes docs fixes.** Working features your docs do not mention go to
  `qa/manual-additions.md` for you to review. It never edits your docs.
- **Plain files, no setup** beyond Playwright MCP: one `SKILL.md`, no database, no packages.

## Usage

```
/qa-test-standalone                      # 5 use cases, untested first
/qa-test-standalone --count 10 --type negative
/qa-test-standalone --role admin
/qa-test-standalone --id UC-ORD-002,UC-ORD-004
/qa-test-standalone --url http://localhost:5173
```

The first run asks for the app's URL and a test account per role, then writes
`qa/test-config.json` and adds it to `.gitignore`.

**Needs:** Playwright MCP (`claude mcp add playwright -- npx @playwright/mcp@latest`) and use cases
in `qa/usecases/*.jsonl`. `qa-generate-standalone` writes those from your docs, or you can write
them by hand: one JSON object per line with `id`, `role`, `title`, `steps`, `expected_result`.

If Playwright cannot find a browser, give the server one you have installed, for example
`--browser msedge`. A browser path that contains spaces goes in a Playwright MCP `--config` file.

## Example (a real run)

Input, in [`examples/`](examples/):
- a demo order app with 8 planted bugs;
- its one-page [manual](examples/docs/manual/orders.md);
- 10 [use cases](examples/qa/usecases/orders.jsonl) for 4 roles.

The tester got no source code and no list of bugs. One run with Claude Sonnet 5.5 took 5.6 minutes
and cost $1.30 at API prices. It produced:

- **8 bug reports, one for each planted bug, and no false alarms**:
  [`qa/bugs/`](examples/qa/bugs/), each with steps, expected versus actual (quoting the manual) and a
  [screenshot](examples/qa/runs/20261222-112911/). One example:

  > **Total applies the discount to one unit only when quantity is above 1** (2 - High)
  > Total shows `98.00` (5 x 20.00 = 100.00, minus 10% of a single unit's price, 2.00).
  > Expected `90.00`: "The total is the unit price times the quantity, less the discount on that whole amount."

- **A permission leak that no use case asked about:** the operator can see and use Approve.
- **No duplicate:** a second use case met the broken CSV export again. The tester added a
  "Re-confirmed" note to [BUG-0007](examples/qa/bugs/BUG-0007.md) instead of filing it twice.
- **An undocumented feature:** the `/` shortcut, proposed in
  [`manual-additions.md`](examples/qa/manual-additions.md).
- A [run summary](examples/qa/runs/20261222-112911/summary.md) and the
  [history](examples/qa/runs/history.jsonl) that the next run picks from.

This is one run on one small app whose manual states the correct behaviour clearly. Real apps
and real docs are harder.

## Limitations

- Web apps only, through a browser. No native mobile or desktop apps, and no API-only testing.
- It needs test accounts, one per role, on a test or staging copy of the app.
- Captchas, two-factor sign-in and single sign-on through a third party stop it at the sign-in step.
- Steps that need another tool than the browser (`git push`, `curl`, an API client) are recorded as
  blocked, not run.
- GitHub Issues get the screenshots' local paths, not the images: `gh` cannot upload them.
- Results depend on the use cases and the docs. It checks what they say, and it notices only
  some of what they leave out.
- It is an agent, not a test suite: two runs of the same use cases can take different paths and
  word a bug differently. Review the reports before you act on them.
- Each use case costs a few browser round trips. Ten use cases take several minutes.
- Screenshots stay as files: GitHub issues list their paths but do not attach them.

MIT licensed.
