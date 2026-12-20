# QA Use-Case Generator from Documentation

Point your agent at a product manual and get a ready test catalogue: for every smallest section
of the docs and every user role, realistic **happy-path, edge-case, negative and permission**
scenarios with preconditions, concrete steps and an observable expected result.

- **Zero setup.** One `SKILL.md`. No database, no scripts, no packages, no pre-approved permissions.
- **Roles included.** Uses your `qa/roles.json`, or infers the roles from the docs and writes one.
- **Plain files out.** `qa/usecases/<chapter>.jsonl` (machine-readable) and
  `qa/usecases_md/<chapter>.md` + `INDEX.md` (human-readable, reviewable in a PR).
- **Compatible** with the `qa-test` skill from [persona-qa](https://github.com/KwadratowyMelon/persona-qa),
  which runs the cases in a browser.

## Usage

```
/qa-generate-standalone docs/manual
/qa-generate-standalone docs/manual --chapter "Invoices" --per-section 4
```

## Example

Input — [`examples/manual/invoices.md`](examples/manual/invoices.md):

```markdown
# Invoices
## Create an invoice
Accountants create invoices from the Invoices page ... Viewers can only browse invoices.
```

Output — [`examples/qa/usecases/invoices.jsonl`](examples/qa/usecases/invoices.jsonl) (one line per case):

```json
{"id":"UC-INVOICES-003","section_number":"1.1","section_title":"Invoices > Create an invoice","role":"viewer","type":"permissions","title":"Viewer cannot create an invoice","steps":["Sign in as viewer@example.com.","Open Invoices and look for New invoice.","Open /invoices/new directly."],"expected_result":"The button is hidden and the URL shows an access-denied page; no invoice is created and no 500 error appears.", "...": "..."}
```

and the same cases as Markdown in [`examples/qa/usecases_md/invoices.md`](examples/qa/usecases_md/invoices.md).

## Limitations

- Reads local text/Markdown files. A wiki must be cloned or exported to a folder first; PDFs and
  Word files need converting to text.
- Use cases are only as good as the docs: undocumented features get no cases, and the agent
  is told not to invent them. Review before relying on them.
- Generates cases; it does not run them. Use `qa-test` or your own runner for that.
- Large manuals take many tokens; scope with `--chapter`.
- Test accounts are placeholders (`<role>@example.com`); map them to your own test users.

MIT licensed.
