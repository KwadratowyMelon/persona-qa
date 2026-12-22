# Review: Docs To Test Cases demo

- **Structure:** "watch it work" on one stage. A hook, then one agent window stays on screen while its
  content changes: the command, sections, roles, use cases, coverage, CSV, and the end card.
  The video runs 38.7 s at 1920×1080 and 30 fps.
- **Content:** everything inside the window is real output from `skills/qa-generate-standalone/examples/`.
  Each string's source is in `facts.md`. The window frame itself is drawn for the video.
- **Checks:** `check` reports no errors. `probe-mp4` passes. I looked at contact sheets of the
  preview and of the rendered MP4.
- **Warnings kept on purpose:**
  - `film_silent`: there is no sound, because the video has to work when it autoplays muted.
    Music can be added later.
  - `line_unread`: the case-id ticker and the tab swaps are texture; the big counter and the
    column names carry the meaning. The same goes for truncated CSV cells.
- **Palette:** a cool light grey ground (`#f1f3f6`) replaced the first warm cream one, which a design check flagged as a default choice.
- **Weakest shot:** the CSV beat. Each tab is shown for only about 1.5 s, and the lower third of
  the window is empty. With more time I would show fewer rows at a larger size.

## Pass 3: tester scenes (2026-12-22)

- Added `test` (35.55–46.05 s): the real order 1009 screenshots from the tester's example run,
  the wrong total and the operator's Approve boxed, then bug cards BUG-0001 and BUG-0002.
- Added `bugs` (46.05–52.35 s): the eight filed bugs and the BUG-0007 re-confirmation.
- Hook and end card now name the pack ("QA Tester Pack") and both commands. Total 56.05 s.
- `check`: 0 errors. Fixed in the new scenes: 26 px severity pills raised to 28 px; card and tag
  holds lengthened to their reading floors; `data-hold` on the re-confirmation line (dead_stretch);
  the test scene starts after the agent window has left (they overlapped at 35.4 s).
- Kept: film_silent and the earlier line_unread warnings on the case ticker and CSV cells.
