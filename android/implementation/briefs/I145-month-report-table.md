# I145 · Month report table — implementation brief

## Assignment

- **Design decision:** issue #145, December 16, 2026. Implement the Android
  on-screen table only. **R1**: an isolated presentation adapter for an
  existing read result. No new dependency, calculation, navigation or state
  owner. This is a design handoff, not approval of an implementation candidate.
- **Design base:** `origin/master` at `6e5198fc4b68779135c85dcefcc5cf80da53943b`.
  **Implementation prerequisite:** use the coordinator's effective base with
  the Android I136 changes (`ace3e46123dfc3f811766469e00d1a35d81fd099`, issue
  #141, or its integrated equivalent). They are **not** on the design base.
  The I136 Android test extension is in that commit on `issue/141-column-sanity`
  and in the phone batch at `27f1bc7`. Verify
  `ColumnSanityAssertions.kt` and the A13/A14 block before starting; if absent,
  ask the coordinator to sequence I136 first. Do not import unrelated I136
  changes or fork its assertion helper as part of #145.
- **Governing baseline:** specification v1.4 at the design base,
  [Month report and Share](../../specification/chapters/03-reports-data/03-02-report-screens.md#month-report-and-share),
  `REP-MONTH-01`, `REP-SHARE-01`, `T-REP-MONTH-01`, `T-REP-SHARE-01`, and
  I136 A13/A14. This brief supersedes the **result area only** of mockup
  `REPORT-MONTH` (`reports.json`, board callout 1); use the sketch below to
  review the new result area. The current cards are read-only; do not add a
  card tap or another detail route based on the older mockup.

Read in order: `MonthReportScreen.kt` (`MonthReportScreen`, `ReportBody`,
`PeriodCategoryRow`); `ReportTable.kt` (entire file) and `ReportsScreen.kt`
(`ReportRow`); `BalancePresentation.kt` (`fullLabel`, `formatHours`);
`core/CoreModels.kt` (`MonthPeriod`, `MonthReportResult`);
`MonthReportViewModel.kt` (`begin`, `selectMonth`, `share`);
then `MonthReportShareTest.kt` and I136's `ColumnSanityAssertions.kt`.

| Authorized source files (all Kotlin paths relative to `android/app/src/`) | Change |
| --- | --- |
| `main/java/com/westmouthbay/useorlose/calendar/MonthReportScreen.kt` | Replace `ReportBody` with an `internal` `MonthReportBody(result: MonthReportResult)` (also the production test seam), remove `PeriodCategoryRow`, keep the screen shell. |
| `main/java/com/westmouthbay/useorlose/calendar/MonthReportTable.kt` (new) | Month-only `MonthReportTable`, `MonthReportTableRow` and `resolveMonthReportColumnWidths`; only month report presentation may call them. |
| `main/res/values/strings_month_report.xml` (new) | `report_month_col_leave_type` = `Leave Type`, `report_month_col_earned` = `Earned`, `report_month_col_used` = `Used`, `report_month_col_at_close` = `At Close`, `report_month_col_balance` = `Balance`, `report_month_scroll_columns` = `Scroll sideways to see all columns.`, `report_month_value_a11y` = `%1$s, %2$s: %3$s hours` (leave type, column heading, formatted amount). |
| `androidTest/java/com/westmouthbay/useorlose/calendar/MonthReportShareTest.kt` | Reconcile fixture, A13/A14, captures and Sharesheet assertions below; add two layout cases exercising the real `MonthReportBody`. |

No changes to `ReportRow`, shared `ReportTable`, `ColumnSanityAssertions.kt`,
ViewModels, routes, activity, manifest, root `strings.xml` (leave the now
unused combined-totals resource alone), or fixtures. No README, Gradle,
`.github/`, or root passdown edits. Out of scope: Pay period report (including
its landscape request and PNG), chart tables, Calendar Share, month report
export/renderer/cache behavior or bytes, desktop equivalents and ledger.

## Behavior and contracts

Use one **bespoke Month report table per existing pay-period card**, not a
single wide table combining periods. This repeats the headers where needed
and keeps the dates tied to the correct table. Shared `ReportTable` fill mode
uses a fixed label and equal weighted values; its body cells auto-shrink on
one line and ellipsize at 10 sp, including label cells. Its scroll mode takes
fixed widths and forces single-line headers; its fit exception is for one
label/one value only. Changing those policies for all callers is unnecessary
and would put existing chart tables and #127 at risk. `ReportRow` does not
provide common column positions. Use a two-column version of the Month
table in Today's balances; do not invent Earned/Used/At Close values for it.

- Retain period order from `result.periods`, number from `period.number`
  (existing `index + 1` fallback), and `formatDay`/existing resources for span
  and payday, with `Payday —` for null. Keep the span and payday as two
  separate full-width lines **above** the grid, not table cells.
- Iterate `period.close.keys.sorted()` as now; use `BalancePresentation.fullLabel`
  and read that key from `earned`, `used`, and `close`, respectively. Keep the
  existing `?: 0.0` fallbacks and zero rows. Do not change the category order,
  drop rows, reconstruct totals, or derive Today from a period. Format all
  amounts once with `BalancePresentation.formatHours` (two decimals; no change
  to sign, decimal separator or rounding). Period columns are all hours with
  no per-cell suffix; Today's `result.today.keys.sorted()` still uses `hours_value`
  (`90.00 h`, etc.) and the same formatter. Today stays tied to the frozen/as-of
  clock even when the displayed month changes.
- Keep selector, Back, Share menu/intent/error, loading and unavailable
  behavior at their existing boundaries. On an empty period list, no period
  cards; with empty rows in a section, keep the card and its metadata/heading
  but don't render an empty grid. No new state, reads, writes or retries.

## Screen and resource checklist

Within the existing vertically scrolling screen (16 dp screen margins):

```text
2026 · January                        existing screen/month chrome unchanged
┌ Pay period 1                      ┐ rounded surfaceVariant card
│ Jan 11 → Jan 24                    │ metadata stays fixed horizontally
│ Payday Jan 30                      │
│ Leave Type       Earned Used At Close
│ ────────────────────────────────── │
│ Annual leave       6.00 14.00   92.00
│ Sick leave         4.00  0.00   24.00  (selected example rows, not the full list)
└                                    ┘
... repeat for pay period 2 ...
┌ Today’s balances                  ┐
│ Leave Type                    Balance
│ ────────────────────────────────── │
│ Annual leave                  90.00 h
│ Sick leave                    20.00 h
└                                    ┘
```

- Keep 12 dp corners and 8 dp outer vertical card spacing. Use 12 dp
  horizontal and vertical inner padding. `titleMedium` card titles;
  `bodyMedium`/`onSurfaceVariant` for the two separate, wrap-enabled metadata
  texts (2 dp apart); 10 dp before the table. `titleSmall`/`onSurfaceVariant`
  header; `bodyMedium`/`onSurface` body. Use the same `Row` for headers and
  data, 8 dp gaps, 4 dp vertical row padding and centered vertical alignment;
  no fixed row height. Full allocated width for each `Text` cell. Label text
  aligns Start, figures and their headers align End. Use a 1 dp Material 3
  `HorizontalDivider` after the header and `outlineVariant` row separators
  between data rows. Dividers move with the grid, not the card metadata.
- **Width policy** (`resolveMonthReportColumnWidths`): measure against the
  actual bounded card content width (subtract both 12 dp insets from the card
  width), in pixels. Resolve once for all period grids for that displayed
  month, using **all** those rows so every period lines up at the same scroll
  position. Resolve Today independently. Floors in dp, before measurement:

  | Grid | Leave Type | Earned | Used | At Close | Balance |
  | --- | ---: | ---: | ---: | ---: | ---: |
  | Period | 112 | 56 | 56 | 64 | — |
  | Today | 112 | — | — | — | 72 |

  Increase the label floor to fit the longest whitespace-delimited word in its
  labels/header (measure the word in the style in which it renders). Increase
  each numeric floor to fit the widest **entire formatted value** in its column
  and its widest header word, using `TextMeasurer` with the realized styles,
  density, font scale, layout direction and resolver. Measure one line
  unconstrained and add 1 px to measured needs for rounding. Recalculate when
  text, typography, available width or density/font scale changes. Reserve the
  gaps first. If there is spare width, give it to period columns in the ratio
  `2:1:1:1` (residual pixels to Leave Type); all Today spare width goes to its
  label. If short, use the measured floors as the content width. Use that same
  resolved grid for every row; do not let individual cells size their column.
- **Fit and orientation:** header/label cells wrap naturally at words, no
  maximum line cap or ellipsis; aim for 1–2 lines for the English fixture
  labels in reference portrait and permit more lines for long/localized
  labels or accessibility sizes. Numeric cells are one line, no wrapping or
  ellipsis. No cell auto-shrinks. At 393 dp the width budget is about
  `393 − 2×16 − 2×12 = 337 dp`; the four-column floor including three gaps is
  `112 + 56 + 56 + 64 + 24 = 312 dp`. Default Roboto 14 sp puts a token like
  `1234.567` at about 60 dp (the screen actually displays `1234.57` from that
  input); even roughly 64 dp per numeric column leaves about 121 dp for the
  label. These are estimates, not hardcoded font metrics; fixture and stress
  values must fit at 393 dp/1.0. Landscape uses the same rules and the normal
  Android orientation policy. No lock, orientation prompt, manifest/lifecycle
  change, or new guarantee about keeping a manually selected month across
  Activity recreation. The existing route can reload its original month;
  verify the same table is usable again after recreation.
- **When the floors exceed the viewport** (narrow windows, wide amounts or
  2.0 font scale), render `report_month_scroll_columns` in `bodySmall` above
  the clipped-to-viewport grid. Use one Compose `horizontalScroll` container
  per overflowing grid with header, separators and **all rows together**.
  No sticky label or separate row scrollers; scroll left/back to recover
  the labels. Period metadata and Today heading do not pan. Ordinary vertical
  scrolling remains the screen's; no nested vertical scroller. Only attach
  horizontal scroll semantics and show the hint when overflow exists. Start
  at logical Start for a newly selected month, with scope keyed by year/month
  and card identity; one card's pan never moves another.
- Preserve text semantics with row-major reading order and real `Text` nodes
  (do not replace them with a canvas or merge away the cells). Mark card titles
  as headings. On a numeric cell, expose the category, metric and full
  amount/units via `report_month_value_a11y` (e.g. “Annual leave, At Close:
  92.00 hours”); do not append a second `h` to the spoken Today amount. Verify
  TalkBack announces each amount once and provides the native scroll action
  in the overflow case. No focus or action for dividers; no faux clickable rows.
- Tags: preserve `month_report_back`, `month_report_month`,
  `month_report_share`, `month_report_period_${index + 1}`,
  `month_report_today`. Under each card tag `<card>` add `<card>_header`,
  `<card>_row_<categoryKey>`, and `<card>_scroll` only when the horizontal
  viewport is active. Tag each actual `Text` cell as `<rowTag>_<columnId>`
  with IDs `leave_type`, `earned`, `used`, `at_close`, `balance` as applicable
  (also use this convention with the header row tag). This disambiguates
  identical amounts in the **same** row. Scope exact dates under their card.

## Verification

**Fixture and read-only baseline.** `android/qa/fixtures/calendar-2026/`,
`android/qa/fixtures/calendar-2026.manifest.json` (file SHA-256
`03e6c7066ed01de33ad4717d3b84b858cce4803ee683af5b98dae1036bb682cf`), store
tree digest `03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9`.
The fixture manifest records desktop source `7041ce9e9921dd4c407595ed3269de1aca43e699`;
it is not the implementation base. `CalendarUiTestBase` uses
`CalendarDeveloperConfig`'s fixed **2026-01-16**; manifest zone
`America/New_York`; English (US) for the examples. Host run at the design base:
`PYTHONPATH="$PWD/src" /home/jlguthri/bin/fedleave/.venv/bin/python -m pytest -q tests/test_read_api.py tests/test_report_data.py -k month_report`
returned **3 passed**. Read-only `read(..., {"operation": "month_report",
"year": 2026, "month": 1 or 2}, local_date="2026-01-16")` confirmed the
fixture values below. No device checks run for this design-only commit;
[I15 QA](../../qa/reports/I15.md) and I136 QA (`android/qa/reports/I136.md` on
the prerequisite base) cover the old UI.

**Exact test deltas and acceptance cases** (all methods in
`MonthReportShareTest`):

1. **I145-01 / A13:** `monthReportShowsJanuaryPeriodOneFigures` keeps the
   existing `Jan 11 → Jan 24` and `Payday Jan 30` expectations; scope to
   `month_report_period_1`. In I136's A13 block keep the one-line checks at
   default scale; replace `assertCellsDoNotOverlap(span, payday, ...)` with
   vertical order (`span.bottom <= payday.top + 1 px`, then the header below
   payday). Replace the combined-string assertion with the four exact cells
   under `month_report_period_1_row_annual`: `Annual leave`, `6.00`, `14.00`,
   `92.00`; also assert `Sick leave`, `4.00`, `0.00`, `24.00` in the sick
   row. Assert the four exact headings in order. Period 2 remains in January:
   `Pay period 2`, `Jan 25 → Feb 7`, `Payday Feb 13`; check full span/payday
   and the annual row `Annual leave`, `6.00`, `3.00`, `95.00`.
2. **I145-02 / A13 geometry:** replace `monthReportCategoryLabelsStayHorizontalWithoutOverlap`
   with `monthReportPeriodTablesAlignHeadersAndFullLabels`, annotated
   `@ColumnSanity`. Remove old combined totals match, `width >= 80.dp`,
   `height <= 32.dp`, and `totals.top >= label.bottom` (the numeric cells
   now share the row). At reference size assert at most 2 lines for fixture
   labels (include `Administrative leave` and `Paid parental leave`), 1
   line for each number and 1–2 for headers; no clipped/ellipsized text.
   Check exactly four nonoverlapping cells in header and body rows, common
   column starts/ends within 1 px (also compare the annual rows across
   periods), and End alignment of realized header/value text. No horizontal
   scroll affordance on either fixture grid in default-scale portrait or
   landscape. Replace `issue32-month-report-period-rows` capture with
   `month-report-january-portrait` / `month-report-january-landscape` in this
   test, named by actual orientation; frame a header and at least the annual row.
3. **I145-03 / A14:** in the January figures test keep `90.00 h` and `20.00 h`
   **including ` h`**, but scope to `month_report_today_row_annual` and
   `month_report_today_row_sick`. Replace the unscoped I136 one-line checks
   with row-scoped ones; add `Leave Type | Balance` headers, the matching full
   labels (including a long label in a separate row), alignment/no overlap
   as in A13, and no Earned/Used/At Close columns in Today. Mark the January
   figures test `@ColumnSanity` as well (the original I136 block was not
   annotated). Capture `month-report-today`. Scroll to the individual
   header/row before inspecting it, not to the tall enclosing card; use
   `reports_month_report.performScrollTo()` before clicking in
   `openMonthReport` so that entry works in a shorter landscape viewport.
4. **I145-04 / width pressure:** add `monthReportStressValuesFitReferencePortrait`
   and `monthReportLargeTextPansHeaderAndRowsTogether`, both `@ColumnSanity`.
   Render the real `MonthReportBody` in a vertical scroller with the production
   16 dp screen insets in a portrait-width host (393 dp within device rounding).
   Inline typed fixture only: `MonthReportResult(2026, 1, ...)` with one
   unnumbered Jan 11–24 period, null payday, `admin` earned `1234.567`, used
   `1234.567`, close `-1234.567`; `annual` in `close` with `0.0` and absent
   from earned/used; Today `admin` = `1234.567`. At 1.0 the admin label wraps
   to two readable lines and both grids fit without scrolling. Assert
   `Pay period 1`, `Payday —`, `1234.57 | 1234.57 | -1234.57`, the numeric
   `0.00` defaults and `1234.57 h`; **do not change display precision** just
   to show the input token. At 2.0 (override `LocalDensity` as in
   `ReportTableAutoFitTest.setAppContentAtFontScale`), require the overflow
   hint and native horizontal scroll range in the period grid. Scroll to
   its far end: `At Close` and `-1234.57` fully in view and aligned, no
   shrinking/ellipsis or clipping inside the numeric cells. Card span/payday
   keep their X position; scroll back to reach the full label again.
   Continue vertically to Today; its figures remain reachable. Capture
   `month-report-large-start` and `month-report-large-end`.
5. **I145-05 / navigation and orientation:** `monthSelectorSwitchesTheReportMonth`
   keeps the assertion that `Jan 11 → Jan 24` is absent and adds a visible
   February table header under the newly loaded first card.
   `monthReportShowsYearPayPeriodNumbers` retains `Pay period 3` and
   `Pay period 4` and `issue58-month-report-february-periods`; check period 4
   metadata `Feb 22 → Mar 7` and `Payday Mar 13` with headers underneath.
   Check Back and the existing tab-reset/navigation tests. Open January,
   rotate to landscape and back using the normal activity recreation path,
   then check the January figures and Today are still reachable; no blank
   grid, orientation lock or loss of Back/Share access. Retaining a secondary
   month selection through recreation is not part of this test.
6. **I145-06 / sharing and preservation:** keep both `zMonthReportShare…`
   tests last. Check the real chooser and cancel it. For each format hash
   the **new** attachment (compare same-extension file names before/after,
   not first UUID-sorted cache entry); require exactly one new file. Keep
   PNG's existing `month-1920` SHA-256 and strengthen the existing nonempty
   PDF check to the same January/fixed-Today `calendar-pdf` golden used by
   `CalendarShareTest` (`tests/goldens/renderer/manifest.json`):
   PNG `c4dc039285f29dedff0fd98aa4f308e5118277cd9a57e91c43548479e16924dd`;
   PDF `c927592a9fb1b20d8a9f4aade5ac8657648d480e475cebea6863b6b12f077df1`.
   Check that `(dependencies.store.open() as OpenResult.Ready).snapshot`
   has identical generation ID and file contents before app entry and after
   share cancellation, without interacting with the app UI again. No
   renderer, share plumbing or ledger diff.

Use I136 `rowTextNode` or unmerged cell tags, `assertTextFits` and
`assertRowCellsDoNotOverlap` on the real layout. Use `assertTextFits`'s returned line layouts
to check full character consumption, line extent within each cell (1 px
tolerance) and unchanged `bodyMedium` font size where relevant. Do not trust
`hasVisualOverflow` for soft-wrapped text on this Compose line, or semantics
strings alone. Check that an edge cell being asserted in the scroll test is
**fully** within the viewport, not merely partially displayed. Other captures:
`TabRetapResetTest`'s `reports-retap-from-month-report` captures the Reports list,
not the rows; leave it unchanged. `ReportTableCaptureTest`,
`ReportFeaturesCaptureTest`, and `CalendarVisualCaptureTest` do not pin this
grid. Keep those and `BottomControlsStayAboveSystemNavTest` unchanged.

**Commands** (debug, Pixel 5 `fedleave_test`, API 36, 1080×2340 @ 440 dpi
in portrait). From `android/`, before using the emulator queue:

```bash
export JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64
export PATH="/home/jlguthri/bin/fedleave/.venv/bin:$HOME/Android/Sdk/platform-tools:$PATH"
/tmp/opencode/build-wait.sh ./gradlew :app:assembleDebug :app:assembleDebugAndroidTest \
  :app:testDebugUnitTest :app:lintDebug
```

Run installed APKs and instrument only under the queue (don't nest
`build-wait.sh` inside it). Run in portrait at scale 1.0, then repeat the
geometry/figures methods at default scale in actual landscape; restore the
emulator's orientation and font scale after device checks.

```bash
/tmp/opencode/emulator-run.sh env ANDROID_SERIAL=emulator-5554 bash -ec '
  adb -s "$ANDROID_SERIAL" install -r app/build/outputs/apk/debug/app-debug.apk
  adb -s "$ANDROID_SERIAL" install -r app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
  pkg=com.westmouthbay.useorlose
  adb -s "$ANDROID_SERIAL" shell am instrument -w \
    -e class "$pkg.calendar.MonthReportShareTest" "$pkg.test/androidx.test.runner.AndroidJUnitRunner"
'
```

In the same queue pattern run I136 (`-e annotation
com.westmouthbay.useorlose.calendar.ColumnSanity` instead of `-e class`),
and run the full device regression (omit the filter) for the integrated
candidate. Expect build/JVM/lint green, every I145 and applicable I136 case
green, both attachment hashes unchanged, and no new neighboring-flow
failures. Inspect instrumentation summary, not just the adb exit status.
Pull the new capture set from `files/qa/I145/` through the queue; change this
test class's `captureDirectory()` accordingly. Record exact width/scale and
candidate, screenshots, logs, and TalkBack/rotation checks (portrait and
landscape) in the QA report.

**Risks and flake policy.** The real fixture includes all 19 categories,
not just the short Annual/Sick rows; the long category and a signed/wider
number are distinct checks. At 2.0 the measured word/number floors can total
well over 337 dp; deliberate pan is preferable to reducing the user's font
size or silently dropping digits. Insets in split-screen/landscape reduce
the usable viewport; measure it, not the display size. Check
[the flake registry](../../qa/flakes.md) on the effective base before retrying.
I136 adds the January collision/day-route calendar capture and Add Entry
capture flakes under host memory load; the older balance picker #97 is a
different screen. None waives a month table assertion. The report's own
February popup timeout has historical baseline evidence in
[I32 QA](../../qa/reports/I32.md#findings-fixes-and-retests); I105 later
recorded a green six-case class run after transient timeouts. Record the exact
signature, use the one existing baseline for a matching flake, and recover
month-selector evidence on a responsive device if needed; don't weaken the
assertions or recategorize a new failure as environmental.

## Handoff

Checkpoint 1: presentation + fixture and adaptive tests on the I136 base.
Checkpoint 2: candidate-bound QA, captures, and independent review. Worker
records `android/qa/reports/I145.md` and
`android/implementation/passdowns/I145.md`. Coordinator arranges independent
`android/reviews/code/I145.md` with stable finding IDs and a candidate-bound
Pass/Fail/Blocked disposition linked to QA. No closure without the acceptance
evidence and review, and no push, PR, merge or release by the worker. No open
product decision blocks this layout; selection restoration beyond today's
route behavior and any broader report redesign require a separate owner decision.
