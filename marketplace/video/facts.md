# On-screen facts

Every string in the film, with its source. Paths are relative to the repository root.
`E/` = `skills/qa-generate-standalone/examples/`, `T/` = `skills/qa-test-standalone/examples/`.

| On screen | Source |
| --- | --- |
| QA Tester Pack | pack name, `marketplace/agensi-listing.md` and the pack README in `build_agensi_zip.py` |
| Docs in, test cases out, bugs filed. | written for the film from the pack's two skills (listing §2) |
| Markdown, PDF, Word, Confluence, Notion | formats in the frontmatter `description` and the README "Reads the docs you have" |
| `/docs-to-test-cases docs/usage/access-control` `--export testrail,xray,zephyr` | README usage syntax (`/docs-to-test-cases <path> --export testrail,xray`), with the example's real input folder and all three export targets |
| Markdown lines of `protected-tags.md` | `E/docs/usage/access-control/protected-tags.md` lines 10–22: link and bold markup dropped, text not reworded |
| Section numbers and titles 1.0–2.2 | `E/qa/usecases_md/COVERAGE.md`, "Sections × types" |
| Five role titles and test accounts | `E/qa/roles.json` |
| forbidden: Change repository settings | `E/qa/roles.json`, collaborator `forbidden[0]` |
| Case card UC-PROTECTED-TAGS-002 (type, priority, role, title, precondition, steps, expected result) | `E/qa/usecases/protected-tags.jsonl` |
| Case list ids and types; the count 34 | the two `.jsonl` files in `E/qa/usecases/` |
| First pass 15 cases; 0 cells in 1.1 and 2.1 | `skills/qa-generate-standalone/README.md`, example section (first-pass table) |
| Final counts in 1.1 (1 2 2 3) and 2.1 (1 2 2 1); 34 cases | `E/qa/usecases_md/COVERAGE.md` |
| Does a rule with empty allowed users also block the repository owner? | README example section ("questions the docs leave open") |
| CSV headers and cells for TestRail, Xray, Zephyr Scale | `E/qa/export/{testrail,xray,zephyr}.csv`, first five rows; long cells truncated with an ellipsis |
| `/docs-to-test-cases docs/manual` | README usage line 1 (store build) |

| `/test-app-as-users --count 10` | the tester's usage syntax and the count used in the example run (`T/qa/runs/history.jsonl` has 10 lines) |
| Order 1009 screenshots (total 98.00, Approve, "Order approved.") | `T/qa/runs/20261222-112911/20261222-112911-UC-ORD-002-bug.png` and `-bug2.png`, unedited, cropped |
| Expected 90.00 | `T/qa/bugs/BUG-0001.md`, Expected |
| Operator: not allowed | `T/docs/manual/orders.md` role table (operator: Approve not shown, no), quoted in `T/qa/bugs/BUG-0002.md` |
| Bug cards BUG-0001, BUG-0002 (title, severity, actual, expected) | `T/qa/bugs/BUG-0001.md`, `BUG-0002.md`; "as the manual says" shortens the quoted manual line |
| No use case asked for this | `T/qa/bugs/BUG-0002.md` and `benchmark/bugs.json` (`approve`: `on_path: false`) |
| 8 of 8 planted bugs, no false alarms | `benchmark/bugs.json` (8 bugs) against the 8 files in `T/qa/bugs/`, each matching one planted bug |
| Eight bug ids, severities and titles | first lines of `T/qa/bugs/BUG-0001.md` … `BUG-0008.md`; long titles cut with an ellipsis |
| BUG-0007 met again in a second case: re-confirmed, not filed twice | `T/qa/bugs/BUG-0007.md`, "Re-confirmed (… UC-ORD-039 …)" |
| `/test-app-as-users` | the tester's usage line (store build) |

**Mock, labelled here:** the agent window is a plain frame drawn for the film, not a screenshot
of a particular agent app. Every piece of content inside it is real output from `E/`.
