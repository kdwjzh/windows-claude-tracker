# 0010 Redesign the Usage page around actual usage per period

- Status: accepted (all five stages done: data layer, pace and summary cards, heat map and 5-hour windows, period overlay and multi-column layout, card order)
- Date: 2026-12-04

## Context

The Usage page (v2.0.0) shows a 5-hour line chart for the past 7 days, a bar chart of each long period's peak percentage and an average of the last periods. Real history showed that these answer the wrong questions:

- The 5-hour line is a water level that drops to 0 at every reset, so it doesn't show how much was used or when the limit was hit
- Claude sometimes resets the weekly limit early (seen 2026-11-15: 7d went from 55% to 9% with the same `resets_at`). The peak bar then shows the API's 94% for a week in which 140% was actually used
- Antigravity's `Usage.session` / `long` are the highest of its quota groups. Each group has its own reset time, so the "long" series jumps between groups and can't be split into periods

The maintainer wants the page to answer: is this period's quota enough and when will it run out, when do I use it and when am I blocked, and how does this period compare with earlier ones.

## Decision

The page is rebuilt in five stages (data layer, pace chart and summary cards, heat map / 5-hour windows, period overlay and multi-column layout, card order). This record covers the data rules all stages share:

- `history.db` also stores every reported `Usage.scoped` window as `window = "scoped"` with its label (no schema change). Antigravity's Usage page reads its per-group series from these rows and ignores its `session` / `long` rows (`ui/usage_vm.GROUPED_PROVIDERS`)
- **Long-period increases** are computed from consecutive samples of one series: a rise within one period counts as usage; a drop within one period is an early reset (not usage); in a new period the first sample's percentage counts as usage. "Actual usage" of a period is the sum of its increases, which can pass 100% after an early reset. "API usage" is the latest percentage, as on the widget
- A long period is identified by `resets_at` rounded to the hour. A sample without `resets_at` is skipped. A 0% sample whose period differs from the previous one doesn't start a period: Codex reports `resets_at` as "now + 30 days" before any use, moving forward with every poll
- **5-hour windows** are identified by comparing with the previous sample: `resets_at` within 10 minutes is the same window (it moves by a minute between polls). Rounding to a fixed grid was rejected because a window whose reset falls near a grid boundary would be split in two. A sample without `resets_at` means no window is running; a 0% sample doesn't open a window
- Time at the limit counts only between two consecutive samples that are both at 100% or more (the widget's "Full" rule) and at most 30 minutes apart

## Reasons

- Increases add up correctly across early resets, so periods can be compared by what was really used
- Per-group series keep each Antigravity group's own reset time, so switching which group is highest doesn't create fake resets
- Everything is pure functions over `Sample`s, testable on Linux, and checked against two weeks of real (anonymous) history in `tests/fixtures/history/`

## Known limits

- When the computer is off or asleep, the usage from that gap is counted at the first sample after it, so the heat map shows it in that hour
- If one Antigravity group ever had two buckets with the same period and label, their samples would mix in one series
- A long period whose `resets_at` drifts across the half hour would be split in two; real Claude and Codex data only drift by seconds when usage is above 0

## Alternatives

- Keep the peak bars and add the early-reset jumps on top: still can't show when usage happened
- Store increases instead of samples: would need a schema change and lose the raw data that the rules can be re-run on
