# Benchmark: how many planted bugs does `/qa-test` find?

`app.py` is a small order-tracking app with 8 planted bugs, which can be switched on and off one by one. `/qa-test` gets the user manual and 5 use cases, then tests the running app in a browser. It works in a temporary project without the app's source and without the list of bugs.

```bash
python benchmark/run.py               # all 8 bugs; uses your Claude subscription or API key
python benchmark/run.py --bugs none   # a correct app: everything reported is a false alarm
python benchmark/run.py --id UC-ORD-002   # one use case, a cheap check
python tests/test_benchmark.py        # checks the app itself, free
```

## Results

One run so far, so this is a first look and not an average.

| Date | Model | Planted bugs found | False alarms | Time | Cost at API prices |
|---|---|---|---|---|---|
| 2026-12-14 | Claude Sonnet 5.5 | **6 of 8** | 0 of 6 filed bugs | 4.4 min | $0.85 |

| Planted bug | On the path of a use case | Found |
|---|---|---|
| Discount is taken off one unit only | yes | yes |
| Sorting by Total compares text | yes | yes |
| "Note saved." is shown, but the note is lost | yes | yes |
| Order is deleted without confirmation | yes | yes |
| CSV export ignores the filters | yes | yes |
| Operator can approve orders | no | yes |
| Apostrophe in the customer search gives HTTP 500 | no | no |
| Quantity outside 1-999 is accepted | no | no |

It also found the `/` shortcut, which the manual leaves out on purpose, and documented it.

**What went wrong:** the operator bug was first added as a comment to the discount bug, because both came up in the same use case and `bug-report` treats that as a duplicate. The agent noticed and filed it again as a separate bug. This is fixed: `bug-report` now asks the agent instead of deciding for it. In a check of that use case, both bugs were filed separately, and a second run added comments to them instead of filing them again.

## Limits

- The bugs, the manual and the use cases have one author. The manual states the correct behaviour clearly, which real manuals often do not.
- All 5 use cases are normal daily tasks. `/qa-generate` also writes negative and edge cases, which would probably reach the two missed bugs. That is not measured yet.
- Reported bugs are matched with `bugs.json` by hand. The raw output is in `results/`.
