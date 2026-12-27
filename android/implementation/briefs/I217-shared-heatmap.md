# I217 · Read one shared heatmap at a time in Desktop Analytics

## Assignment

[#217](https://github.com/joshua-guthrie/use-or-lose/issues/217) · M-5 /
CORE-004 · **R1, read/display adapter with byte parity**. Design base:
`origin/release/1.4.1` at `80cd238458bf2a9293be9c0f49d10eda37fb5a01`.
This excludes pending PRs #240 and #241. If either or another earlier PR
lands first, rebase onto the actual release tip and re-pin/recheck before
dispatch or integration. In particular, #241 overlaps `app.py` and
`test_analytics_gui.py`; wait for it before dispatch, then baseline the
integrated renderer too. Prerequisites: [I13](../../qa/reports/I13.md),
[ACCT-005](../../qa/reports/I180.md), [ACCT-006](../../qa/reports/I181.md)
and [CORE-001](../../qa/reports/I184.md). Design pin only; use the
[handoff gate](../../specification/chapters/07-organization/07-03-design-and-implementation-handoffs.md).

## Allowlist and contract

- `src/useorlose/report_data.py`: factor the snapshot-to-`HeatmapResult`
  calculation from `_heatmap_result` / `_heatmap_rows` into a pure shared
  helper also callable with the desktop's already-normalized `list --json`
  snapshot. Both paths use the same date grid, bucketing, cutoff split and
  maximum. Keep the default I13 selector and wire result unchanged; allow
  a named desktop compatibility input/projection for legacy eligibility
  and category text, not a second heatmap engine. Do not fabricate store
  files from `list`, resolve the desktop snapshot twice or change `ReportRequest`.
- `src/useorlose_analytics/analytics.py::analyze_leave_year`: remove eager
  `heatmap` / `heatmap_series` construction and expose the snapshot and
  injected cutoff (reuse the existing context), plus the existing cheap
  selector metadata. Use the same desktop selection inputs for options
  and the shared result. Keep the existing positive-hours/effective
  desktop filter, physical absence for `all-used`, and the existing
  PPL-derived tracking projection for `fmla:used` **only in this legacy
  heatmap view**. Do not substitute the Summary or FMLA accounting rule.
  Preserve ordered options (direction order earned then used; no
  annual/sick earned; omit zero totals), labels including the full PPL and
  FMLA names and “(tracking only)”, and selection keys.
- `src/useorlose_analytics/app.py`: `AnalyticsWindow._render_heatmap`,
  `_render_heatmap_result`, `open_chart` and `_heatmap_drilldown` only
  (plus local state/helpers for this slice). The **Heatmap tab** (Year
  and Monthly Calendars), its table, Open Chart and PNG/CSV export all
  consume the same current result. One selected filter at a time; retain
  at most one result keyed by loaded snapshot/selection/view/cutoff, and
  reuse it for popup/export/drilldown. Do not create all filter grids to
  build the picker. Keep titles, existing desktop PNG render calls,
  filenames, table order/columns, nonzero row filter, and sorted-table
  row-to-date mapping. Drilldown still uses the same existing
  date/direction/category filter over detail rows and returns the same
  original IDs, labels and order. Do not silently tighten the dialog
  to chart-only contributors (the `all-used` dialog can show same-date
  non-absence used rows); do not assign new IDs to synthetic tracking.
  If the loaded year lacks the old option, use `all-used`; no stale grid
  or drilldown after the next year loads. Do not rewrite worker lifecycle.
- `tools/capture_report_baselines.py::capture_analytics_families`:
  update only the obsolete `heatmap_series` accessor. Tests:
  `tests/test_analytics.py`, `tests/test_analytics_gui.py`,
  `tests/test_report_data.py`. No Android, renderer, seasonality, ledger,
  bridge, CLI, fixture or golden writes. Android stays on I13
  `report_result` + shared render, including current monthly layout/taps.

## Oracle, focus and goldens

- Calendar input: `android/qa/fixtures/calendar-2026/`, manifest
  `android/qa/fixtures/calendar-2026.manifest.json`, tree SHA-256
  `03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9`,
  `2026-01-16` America/New_York. All-used has 364 ascending dates starting
  Jan 11; Jan 13 **8 / 0 / 8** (through cutoff/future/total), drilldown
  `20260113-001`; Jan 16 **2 / 0 / 2**; Jan 22 **0 / 4 / 4**;
  Jan 25 **0 / 3 / 3**; Jan 12 zero and no nonzero table row.
  Cover empty series, category/direction switch, view switch, sorted
  drilldown, and switching to a year without the active filter. Use a
  literal case with PPL 8, comp-used 2, explicit FMLA used 1 and denied
  annual 9 on the same day: chart all-used **10**, comp-used **2**,
  FMLA tracking **9** (1 explicit + 8 derived); denied excluded.
  The all-used dialog keeps the explicit FMLA detail ID although the
  chart excludes its hour. Compare each dialog's IDs to the exact base.
  Count calls:
  no full grids while preparing options, one for the selected result,
  none on Open Chart or table double-click.
- Offscreen, capture actual tab/export PNG bytes and table/CSV rows for
  both views on frozen base and candidate with the same toolchain. Require
  **byte equality to the effective base**, including for non-default
  selections; no visual delta or rebaseline. Preserve
  `tests/goldens/analytics/heatmap-{year,month}-2026.png` (at design base:
  `6e7c9b2f4de254377a68c360c43272e50b6328911be34a0b4f2fae2a8ffd0c2e`,
  `0c4c7a24096ee8987a46aeafdef7ab80d4a727877581c254f7a19b26e09cb868`)
  as historical characterization files, not substitutes for current
  Qt captures. In disposable working copies run `python
  tools/capture_report_results.py`, `python tools/capture_renderer_goldens.py`
  and `python tools/capture_renderer_hit_regions.py`; tracked typed output,
  renderer manifest (including hi-res), and hit regions stay byte-identical
  to the same-base oracle. Include a nondefault I13 result comparison as
  the Qt and phone legacy policies are not identical.
- From root, using the worktree venv and `QT_QPA_PLATFORM=offscreen`:
  `python -m pytest -q tests/test_analytics.py tests/test_analytics_gui.py
  tests/test_report_data.py tests/renderer_equivalence.py
  tests/test_renderer_hit_regions.py`; then `make PYTHON=.venv/bin/python check`.
  From `android/` with Python 3.13 on PATH and
  `JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64`, use
  `/tmp/opencode/build-wait.sh ./gradlew :app:assembleDebug :app:testDebugUnitTest
  :app:lintDebug`. After checking `android/qa/flakes.md`, use
  `ANDROID_SERIAL=emulator-5554 /tmp/opencode/emulator-run.sh
  /tmp/opencode/build-wait.sh ./gradlew :app:connectedDebugAndroidTest
  -Pandroid.testInstrumentationRunnerArguments.class=com.westmouthbay.useorlose.calendar.HeatmapReportScreenTest`.
  Expect zero failures/errors; compare input file digests before/after
  repeated reads.

## Handoff and issue comment

Worker records: `android/qa/reports/I217.md`,
`android/implementation/passdowns/I217.md`; planner verdict and evidence:
`android/reviews/code/I217.md`. `git diff --check <effective-base> HEAD`
must pass. Owner reviews and merges only after candidate review and CI.

> Brief: `android/implementation/briefs/I217-shared-heatmap.md`. Pinned base:
> `80cd238458bf2a9293be9c0f49d10eda37fb5a01` (`release/1.4.1`).
> Desktop loads one heatmap filter at a time. The checks keep its exports
> and drilldown records unchanged. Recheck after #241 lands.
