# Benchmark: how many planted bugs does `/qa-test` find?

`app.py` is a small order-tracking app with 8 planted bugs, which can be switched on and off one by one. `/qa-test` gets the user manual and the use cases, then tests the running app in a browser. It works in a temporary project without the app's source and without the list of bugs.

```bash
python benchmark/run.py               # all 8 bugs; uses your Claude subscription or API key
python benchmark/run.py --bugs none   # a correct app: everything reported is a false alarm
python benchmark/run.py --id UC-ORD-002   # one use case, a cheap check
python tests/test_benchmark.py        # checks the app itself, free
```

## Results

Claude Sonnet 5.5, 2026-12-14:

| Run | Use cases | Planted bugs found | Bugs filed | False alarms | Duplicates | Time | Cost at API prices |
|---|---|---|---|---|---|---|---|
| 1 | 5 normal tasks | 6 of 8 | 6 | 0 | 0 | 4.4 min | $0.85 |
| 2 | 5 normal + 5 negative | **8 of 8** | 8 | 0 | 0 | 8.2 min | $1.04 |
| 3 | 5 normal + 5 negative | **8 of 8** | 9 | 0 | 1 | 6.6 min | $0.89 |
| 4, app without bugs | 5 normal + 5 negative | none to find | 0 | 0 | 0 | 3.8 min | $0.72 |
| 5, two sessions | 5 normal, then 5 negative | **8 of 8** | 8 | 0 | 0 | 8.7 min | $1.48 |

| Planted bug | Run 1 | Run 2 | Run 3 | Run 5 |
|---|---|---|---|---|
| Discount is taken off one unit only | yes | yes | yes | yes |
| Sorting by Total compares text | yes | yes | yes | yes |
| "Note saved." is shown, but the note is lost | yes | yes | yes | yes |
| Order is deleted without confirmation | yes | yes | yes | yes |
| CSV export ignores the filters | yes | yes | yes | yes |
| Operator can approve orders (in no use case) | yes | yes | yes | yes |
| Apostrophe in the customer search gives HTTP 500 | no | yes | yes | yes |
| Quantity outside 1-999 is accepted | no | yes | yes | yes |

What this shows:

- **The use cases decide what is found.** Run 1 missed the two bugs that need unusual input. With negative use cases for them, every later run found both. Luck plays a part too: in run 5 a normal use case already turned up the apostrophe bug.
- **The agent also looks around.** No use case covers the operator's Approve button, and every run reported it.
- **One bug, two use cases.** In run 3 the broken export was filed twice, from two use cases. Since then `bug-report` asks about similar open bugs of every use case. In run 5 the second session, which knew nothing of the first, met two bugs again and commented on both instead of filing them.
- **Undocumented features are hit and miss.** The manual leaves out the `/` shortcut on purpose. Runs 1, 2 and 5 found and documented it, runs 3 and 4 did not.

Run 1 also showed that `bug-report` merged different bugs of one use case. That was fixed before run 2, together with two small unplanned flaws of the demo app.

## Where the use cases come from

The first 5 are written by hand. The other 5 were written by `/qa-generate`, which saw only the manual. It made 36 new use cases. The first `negative` one of each of the 5 sections was taken, a rule set before the generator ran. It took 1.5 minutes and $0.23.

## Limits

- Five runs of one model on one small app. A real app is larger and its bugs are less isolated.
- The bugs and the manual have one author, and the manual states the correct behaviour clearly. Real manuals often do not.
- With 10 use cases, 7 of the 8 bugs are on the path of one.
- Reported bugs are matched with `bugs.json` by hand. The raw output is in `results/`.
