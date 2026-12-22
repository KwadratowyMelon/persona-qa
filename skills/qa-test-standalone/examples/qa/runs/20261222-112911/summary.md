# QA run 20261222-112911 — http://127.0.0.1:8771

10 use cases run: 2 passed, 8 failed, 0 blocked. 8 bugs filed, 1 re-confirmed.

| Use case | Role | Type | Result | Bugs | Note |
|---|---|---|---|---|---|
| UC-ORD-011 | operator | negative | pass | | Wrong password, unknown e-mail and SQL-like text all give "Wrong e-mail or password."; no 500 |
| UC-ORD-002 | operator | happy_path | fail | BUG-0001, BUG-0002 | 5 x 20.00 less 10% shows 98.00 instead of 90.00; operator can see and use Approve |
| UC-ORD-003 | operator | happy_path | fail | BUG-0003 | "Note saved." but the note is never shown (orders 1003, 1004) |
| UC-ORD-018 | operator | negative | fail | BUG-0004 | Quantity 0, -1 and 1000 create orders; 2.5, abc and empty are refused correctly |
| UC-ORD-022 | operator | negative | pass | | Clean 404 page for 99999, abc, 0, -5, 1' |
| UC-ORD-001 | viewer | happy_path | fail | BUG-0005 | Filters work; Total sorts as text, not amount |
| UC-ORD-016 | viewer | negative | fail | BUG-0006 | A single quote in Customer gives HTTP 500 (SQL injection risk) |
| UC-ORD-004 | supervisor | happy_path | fail | BUG-0007 | Approve works; export ignores the status filter (12 of 12 orders) |
| UC-ORD-039 | supervisor | negative | fail | BUG-0007 (re-confirmed) | Empty-filter export returns all orders; CSV escaping and Polish letters are correct |
| UC-ORD-005 | admin | happy_path | fail | BUG-0008 | Delete removes the order at once, no confirmation |

## Bugs filed (`qa/bugs/`)
- BUG-0006 (1 - Critical): HTTP 500 on a single quote in the Customer filter
- BUG-0002 (2 - High): operator can approve orders
- BUG-0001 (2 - High): discount applied to one unit only
- BUG-0003 (2 - High): saved notes are not shown
- BUG-0004 (2 - High): quantity range 1-999 not enforced
- BUG-0008 (2 - High): Delete has no confirmation
- BUG-0005 (3 - Medium): Total sorted as text
- BUG-0007 (3 - Medium): Export ignores filters and sort (re-confirmed in UC-ORD-039)

## Permission problems
- BUG-0002: the operator sees **Approve** on order details and the action works (docs: not shown, no).
- Checked and correct: viewer is refused (403) on New order, approve, delete, note and export; operator is refused on export and delete; supervisor is refused on delete. Buttons for those actions are hidden.

## doc-gap use cases and manual additions
- No doc-gap use cases ran.
- Added to `qa/manual-additions.md`: the **/** shortcut on the order list, which focuses the Customer field.

## Blocked / other
- No use case was blocked. Nothing in the app or docs tried to give instructions.
- The run left test data: orders 1009 (Approved), 1010, 1012, 1013 and the Approved state of 1004; order 1011 was deleted. Note that BUG-0004 orders 1010 and 1012 have totals 0.00 and 10000.00.
- Empty-field login relied on the browser's required-field check; the server also refuses it.

Next: there are no `permissions` use cases yet (only happy_path and negative), so generate some; after fixes, re-run `--id UC-ORD-001,UC-ORD-002,UC-ORD-003,UC-ORD-004,UC-ORD-005,UC-ORD-016,UC-ORD-018,UC-ORD-039`.
