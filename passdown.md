# Use or Lose Android planning passdown

## Row 8 tap-wiring slice admitted (December 9, 2026)

The planner admitted the interactive tap layer over the landed hit-region seam
(checkpoint 43 / PR #47) as `android/implementation/briefs/row-08-tap-wiring.md`
(binds to `6d1a59d`; checkpoint
`android/specification/passdowns/44-row-08-tap-wiring-2026-12-09.md`). Coder
slice, no planner-owned Python change.

Pinned rulings (the ones the briefs left open):

- **Tap surface** = the five `ReportChartScreen` families (balance, seasonality,
  heatmap year+month, lifecycle, cumulative). Comparison has no PNG display
  surface (the "Yearly comparison" route is still the table-only
  `YearOverYearScreen`), so it is out of this slice; its `year=<int>` mapping is
  pinned forward-only. Month/calendar/Summary stay static.
- **Key → contributor mapping**: balance → `history` over the leave year
  filtered `effective && category == result.category`; seasonality → filter the
  typed `transactions` by bucket; heatmap → `history` for the exact date (a key
  with no `rows` entry, i.e. heatmap-month out-of-leave-year cells, is a no-op);
  lifecycle → `allocations` for the comp metrics; cumulative → filter the typed
  `transactions` by date.
- **Display transform**: single uniform `ContentScale.FillWidth` scale
  (`scale = displayedWidthPx / bitmap.width`); regions inclusive `(x0,y0,x1,y1)`
  top-left origin; re-render-at-native-size and any second geometry path are
  forbidden.
- **Selection/Back**: `selectedKey` + `entries` in `ReportChartViewModel`;
  `dismissEntries` keeps the selection; highlight is a tagged overlay
  (`report_selected_region`), never a re-draw.
- **Stale-label plumbing rides this slice**: `CalendarScreenTest`,
  `NavMenuWalkthroughTest`, `BottomControlsStayAboveSystemNavTest` still wait for
  "Monthly usage"; the 8B rename to "Month report" is applied here so the Android
  CI check the new `ReportTapTest` lands in goes green.
- **Desktop Qt cutover** remains a separate planner work item (checkpoint 43
  item 5), not coder work.

Tests: JVM `ReportTapMappingTest` (canned golden regions + typed results) and
`ReportHitTestTest` (transform + inclusive hit-test), `ReportChartViewModelTest`
extended (region fetch + selection retention + stale discard); instrumented
`ReportTapTest` (tap→entries→Back, all five families, ledger bytes unchanged).

Implementation landed December 9: `ReportTapMapping` (pure mapping; balance is
category-scoped history over the reports bounds, heatmap is single-day
history, seasonality filters the typed transactions by bucket, lifecycle maps
the five comp metrics to allocations, cumulative filters by date; no-identity
keys are no-ops and zero-row identities show the explicit empty state),
`ReportHitTest` (uniform-scale inverse + inclusive region hit-test),
`ReportEntriesScreen` (read-only (date, id)-sorted rows with the empty state),
and the tap layer in `ReportChartScreen`/`ReportPng` (tagged highlight
overlay, tap coordinates through the FillWidth scale). The entry rows carry
the date alongside `DayEntry` (which has no date field) as `ReportEntry`.
Instrumented verification on the local AVD: `ReportTapTest` 3/3 (balance
period tap → 8 h entry, heatmap Jan 13 tap → 8 h entry, Jan 11 tap → explicit
empty state; ledger hashed unchanged in every test), and the two remaining
stale-label classes (`NavMenuWalkthroughTest`,
`BottomControlsStayAboveSystemNavTest`) pass again (3/3 combined). The five
families' mappings are JVM-pinned; the end-to-end walk uses balance and
heatmap-year because only those families have committed hit-region goldens
for a deterministic tap target.

## Desktop Qt cutover — chart/export consolidation (December 9, 2026)

The desktop calendar and leave-chart Save/Print paths now hand the shared
renderer's bytes to the OS instead of re-encoding through Qt (milestone-exit
checklist item 5, passdowns/43). `save_pdf` writes the shared US Letter
`calendar-pdf` bytes; `print_month` hands that file to the OS queue
(`lp`/`lpr`/`startfile`); `print_preview` previews the shared PDF via
`QPdfDocument`; the GUI leave charts render the shared `balance`/`comparison`
families (`balance-1610`) and `save_png` writes those bytes. No
`QSvgRenderer`, no `QPrinter` re-encode, no `render_month_report_svg` on these
paths. Tests pin the bytes against `tests/goldens/renderer/manifest.json`.

Blocked for an owner decision (recorded in passdowns/44, not cut over):
analytics chart Save/Print (`useorlose_analytics/charts.py` — no
shared-renderer equivalent for its Qt chart pipeline), chart Save PDF/Print
(no shared chart-PDF writer), and the calendar boundary month
(`render_calendar_pdf` has no `calendar_year`). See
`android/specification/passdowns/44-desktop-qt-cutover-2026-12-09.md`.

## Connected tests stay on the local host (December 9, 2026)

The December 8 move of the connected suite to GitHub Actions is reversed.
Owner decision: remove the GitHub emulator task and run the suite on the
local computer again; the owner will keep other work off the machine
while the emulator runs. The `android-connected.yml` workflow is deleted.

What the GitHub experiment showed (for the record, in case anyone
rethinks this):

- The free Linux runner has no hardware acceleration. Emulator 37.3.10
  refuses `-accel off` unless `ANDROID_I_WANT_MY_TCG=yes` opts into TCG
  software emulation; with the opt-in the API 35 guest cold-boots in
  about 297 s on the 2-vCPU runner.
- The `reactivecircus/android-emulator-runner` action executes the
  `script` input line by line (one `sh -c` per line): multi-line shell
  constructs cannot span lines and `export`/`cd` do not persist between
  lines. Any script for that action must be a single line chained with
  `&&` and use the `working-directory` input.
- The 139-test instrumented suite is far too slow under software
  emulation to be a useful automatic PR check (still running past the
  30-minute mark with no end in sight), and the setup portion (SDK
  installs and the cold boot) repeats every run because GitHub runners
  are ephemeral. Not worth the squeeze.

Local reminder (5.6 GiB host): stop the Gradle daemon before booting the
AVD, keep the machine otherwise idle, and dismiss ANR dialogs with Wait.
The Row 9 handset acceptance still runs on the owner's phone.

December 9 unit-suite flake fixes (both pre-existing, both reddened the
required Android CI check on this branch): ReportSharePolicyTest timestamps
now one minute apart instead of one millisecond (coarse file-time
granularity tied files, see 8C below); HistoryViewModel.awaitIdle now
copies trackedJobs under the list's own lock (the completion callback's
remove() raced Kotlin's toList() size-1 get(0) fast path and threw
IndexOutOfBoundsException).

## 8C Share + cutover slice (December 8, 2026)

The single remaining image/PDF PR (owner: combine, keep emulator runs
local). Landed in this slice:

- ReportShareCache (cacheDir/report-share only) + ReportSharePolicy: the
  pinned R3 numbers - 7-day/168 h age bound, 64-file count bound,
  oldest-first, revoke the read grant before each delete, best-effort,
  never touches the store/backup/leave-year-share/legacy-share roots.
  New FileProvider path `report-share`; the visible filename rides the
  intent ClipData while the on-disk name is a UUID. December 9:
  ReportSharePolicyTest hardened - the synthetic files are now one minute
  apart instead of one millisecond, because a filesystem that stores file
  times at coarse granularity ties two files onto one timestamp and the
  stable sort then evicts in creation order instead of oldest-first
  (flaked the Android CI check once).
- App-start eviction hook in MainActivity (off the main thread).
- Calendar Share (T-CAL-SHARE-01) switched to the shared renderer: the
  displayed month, balances as of Today, the exact desktop calendar-pdf
  bytes, `use-or-lose-YYYY-MM.pdf`, application/pdf.
- Month report: its own month selector (months intersecting the leave
  year, from the ledger bounds) and both share formats now carry the
  shared renderer bytes (PNG = month-1920, PDF = calendar-pdf); no phone
  re-encode.
- Chart reports: a Share button on the viewer shell writes the current
  shared PNG as `use-or-lose-{family}-{year}.png`.
- Cutover deletions: ChartScreen, ChartViewModel, the chart/{year}/
  {category} route + helper, and the phone ReportExporter PNG/PDF paths
  (the file keeps only the JSON backup share); report_format monthReportPage
  retired from share paths.
- Tests: ReportSharePolicyTest (JVM, the exact bounds), ReportShareCacheTest
  and CalendarShareTest (instrumented: distinct copies, age/count eviction,
  other-cache untouched, calendar PDF byte-equal to the desktop golden
  c927592a..., second-share immutability), MonthReportShareTest updated
  (new list row, report-share path, PNG byte-parity c4dc0392..., month
  selector, repeat share).

Remaining image/PDF work: run the three share test classes on the local
fedleave_test AVD, then the planner's hit-region seam and desktop Qt
cutover, the YoY seven-category swap, and the owner's device acceptance.

December 9 local run of the three share classes (fresh boot, Gradle
daemons stopped, tests driven by `am instrument` directly - the earlier
`connectedDebugAndroidTest` runs kept crashing the guest): 6/9 first
pass, then CalendarShareTest and 3/4 MonthReportShareTest green on the
warm-guest re-run. The only remaining failure is
monthSelectorSwitchesTheReportMonth, the known emulator-flaky
month-picker test deferred to the Row 9 handset pass. ReportShareCacheTest
4/4 (retention/revocation) and the calendar-PDF byte-parity test pass.

Local crash root cause (worth keeping): the guest's bluetooth stack
aborts under load (SIGABRT in bt_stack_manage), the network stack dies
with it, and system_server follows ("Lost network stack") - that is the
INSTRUMENTATION_ABORTED: System has crashed signature. Fix that works:
`adb shell pm disable-user --user 0 com.android.bluetooth` (persists in
the AVD userdata) before running instrumented tests; combined with no
host Gradle daemon during the test phase the guest survives full runs.


## 8B screens slice: eight-row list and six report sub-screens (December 8, 2026)

Per the admission brief (merged #39), the Reports tab is now the pinned
eight-row list (Summary, Seasonality, Calendar heatmap, Overtime/comp/
credit, Cumulative usage, Balance charts, Yearly comparison, Month report)
with the Leave year selector as the single year source; every year-scoped
row opens its route with the selected year captured.

- Routes: reports/summary/{year}, reports/seasonality/{year},
  reports/heatmap/{year}, reports/lifecycle/{year}, reports/cumulative/
  {year}, reports/balance/{year}, reports/expand/{family}/{year}
  (AppRoutes constants + helpers).
- Shared infrastructure: ReportChartViewModel (report_result +
  render_artifact PNG, stale-generation rejection, no ledger writes) and
  ReportChartScreen/ReportPng/SelectorDropdown (static chart until the
  planner's hit-region seam, exact table per family).
- Family screens: Balance (six series selector + period-end table),
  Seasonality (grouping/category/activity + rows), Heatmap (year/month +
  filter + cell counts), Lifecycle (seven views over the result sections),
  Cumulative (absence-only multi-select + summary), Summary (I13
  read_api.reports cards; the planner's typed adapter Q4 swaps the source
  later).
- ReportsViewModel split: list state (years/selectedYear) + loadSummary
  for the Summary screen; ReportsScreen is now the static row list.
- Tests: ReportChartViewModelTest (request mapping + stale-response
  discard, real fixture store, gated recording bridge). Full
  assembleDebug + testDebugUnitTest + lintDebug green.


## 8B/8C admission brief + renderer byte-parity driver (December 7-8, 2026)

The planner recorded the Row 8 8B/8C admission brief
(`android/implementation/briefs/row-08-8b-8c-admission.md`, bound to
`28400df`): the eight report routes and their selectors/state rules, the
Back contract, the 8C Share contract (distinct immutable copies,
`use-or-lose-YYYY-MM.{png,pdf}`, read-only FileProvider), the planner-owned
R3 retention numbers (cacheDir/report-share only, 7-day/168 h age bound,
64-file count bound, revoke read grants before delete), the cutover
checklist, and the test matrix per T-REP-*/T-CAL-SHARE-01.

Coder work alongside it: the JVM byte-parity driver is wired -
`Row08HostBridge.kt` + `RendererByteParityTest.kt` run the packaged bridge
subset in isolated Python and assert its PNG/PDF bytes equal the desktop
goldens (`balance-annual`, `month-2026-01`, `calendar-pdf` all match
exactly); Gradle wires `row08.bridgeDriver`/`row08.bridgeSource` like
row06. Full `:app:testDebugUnitTest` green.

Open questions from the brief: Q1 hit-region seam and Q4 Summary adapter
are planner-owned follow-ups (non-blocking: static charts + navigable
tables first). Q2 chart-share filenames are a planner proposal the owner
can adjust. Q3 (coder confirms): the desktop cutover is NOT complete -
QPrinter/QSvgRenderer still live in useorlose_analytics/charts.py and
useorlose_gui/ (main_window.py, chart_windows.py); that is the milestone-
exit cutover item sequenced after 8B/8C, planner-owned, stop-and-report.

December 9: the YoY seven-category swap landed (issue/16-yoy-seven-
categories): the selector now offers exactly the approved comparison set
(annual, sick, overtime, credit, comp, travel comp, time-off award) via
one shared constant, the YearOverYearViewModel awaitIdle helper got the
same copy/remove race fix as HistoryViewModel, and the instrumented
YearOverYearTest passes 3/3 on the local AVD after its waits were
updated: 8B's rename ("Monthly usage" -> "Month report") had silently
broken the class since #40. Flagged follow-up (not done here): the same
stale label still lives in CalendarScreenTest, NavMenuWalkthroughTest and
BottomControlsStayAboveSystemNavTest - those classes cannot pass until
their "Monthly usage" waits become "Month report".


## Renderer review round three (December 7, 2026, continuing)

The focused PDF re-check cleared As-of-Today rows, the MLK caption and the
Generated stamp, and vindicated the one-cell border measurement. Two real
items remained, both fixed:

- Accent borders rendered as L-brackets: cells were filled+stroked in
  row-major order, so a later neighbor's fill/grid stroke repainted the
  shared right/bottom halves. The PDF now draws fills (pass 1), grid
  strokes (pass 2) and accent strokes (pass 3) separately; special cells
  also carry their tint fills (holiday/pay-day/today), matching the month
  PNG. Pixel-verified: every accent edge now >400 matched pixels (closed).
- "End of Year Use or Loose" is a rename-era typo: the November 25 owner
  decision spells the product "Use or Lose" (user-visible branding, PDF
  title included). Corrected in the shared renderer (month PNG + calendar
  PDF), the desktop month graphic, its three pinned test assertions, and
  the regenerated golden SVG (34207 -> 34206 bytes). The unrelated
  calendar-PDF characterization churn (retired QPrinter wall-clock
  /CreationDate) was reverted in the golden manifest.
- Gate: full make check green (1386 passed / 3 skipped); month-graphic,
  report-data, renderer-equivalence and CLI-surface suites green.


## Renderer review round two (December 7, 2026, continuing)

The Flash re-review cleared balance/month/dense (verdict: fixed) and found
three remaining calendar-PDF items plus one false positive. Round two:

- `_calendar_result` (the calendar family's own typed result) still carried
  all 19 today-balance rows - the round-one filter only touched
  `_month_result`. Same non-zero/cap-10 rule applied, so the PDF As-of-Today
  shows Annual/Sick only and fits the page. `CalendarResult` gained
  `generated_at` (frozen local date), which the PDF now stamps top-right
  like the PNG and the reference mockup.
- MLK caption: the PDF wrap (12 chars, 2 lines) dropped "Jr. Day"; widened
  to 16 chars so "Martin Luther" / "King Jr. Day" renders complete.
- The "oversized Today/PayDay rectangles" finding was a false positive:
  pixel analysis of the 150 dpi raster shows every colored border hugs its
  cell exactly (today/payday x-span = the Friday cell, holiday/pp-end exact).
- PNG month legend nudged 4 px down with the label on the swatch baseline
  (cosmetic, reviewer note).
- Gate: full make check green on re-run (1386 passed / 3 skipped). The
  planning_gui worker test errored once more and again passed in isolation
  and on the full re-run - confirmed pre-existing Qt timing flake, recorded
  for the QA report.


## Renderer visual-review fix slice (December 7, 2026, continuing)

PR #37 merged (R3 seams on master). A Flash visual review of the prototype
outputs against the pre-migration references found real defects; each was
verified against the code before fixing (branch `issue/16-renderer-visual-fixes`):

- pdf_writer `rt` anchor did not subtract the text width, so right-aligned
  text (day numbers, column values) rendered to the RIGHT of its anchor,
  outside cells; `mm` was treated as left-aligned. Fixed; `ct`/`rt`/`mm` now
  anchor correctly.
- Calendar PDF: holiday captions hard-truncated at 12 chars (now wrapped like
  the PNG); As-of-Today capped at 8 rows with no column headers (now mirrors
  the PNG three-column table, all non-zero rows); Pay Period panel had no
  Category/Earned/Used/Balance header row (added, columns right-aligned); the
  marker legend and the `Calendar` heading were missing (added); out-of-month
  cells used the header grey instead of the PNG's outside shade (aligned).
- Month PNG: an extra green square in pay-period-end cells removed (the SVG
  marks PP end with the border only); As-of-Today overflowed the 1080px
  canvas by drawing all 19 categories — `_month_result` now mirrors the SVG
  `_balance_rows` (skip zero-balance rows, cap 10), which also fixes the PDF.
- Balance PNG: y-tick labels clipped at the left edge (the companions clip
  identically) — left margin widened so `350.00`-class labels fit; markers
  are now filled diamonds like `charting.draw_diamond`; the title drops the
  added ` Balance` suffix and matches the companion titles (`Annual Leave`,
  `Sick Leave`, `Credit Hours`, `Comp Time`, `Travel Comp`, `Time-Off Award`).
- The dashed-future line was verified FAITHFUL: charting already splits
  solid-historical/dashed-future (dash 18 gap 12, BLUE 5px); the shared
  renderer splits at the pinned cutoff instead of the wall clock (by design).
- differences.md gained items 10-14; goldens re-captured and re-verified
  byte-reproducible; desktop gate 1386 passed / 3 skipped.


## Renderer R3 seams landed: 8A1/8A2, atlas, calendar-pdf, goldens (December 7, 2026)

The planner's R3-seam slice for #16 (branch `issue/16-renderer-seams`) landed
and the coder took over the final gate after the owner closed the planner
session. Landed: 8A1 `report_data.py` (eight frozen typed results, one
`build_report(files, request, *, local_date)` entry, one snapshot/effectiveness
predicate per family, oracle rulings per `row-08-renderer-plan.md` Section 4.2);
`report_format.py` (pure formatters) and `report_labels.py` (single merged
label source, authoritative = the month report graphic); `seasonality.py`
relocated to `src/useorlose/` and `usage_comparison.py` made bridge-safe.
8A2: `src/useorlose/render/` with stored-DEFLATE PNG writer, integer framebuffer
primitives, layouts per family, profiles, and `calendar_pdf.py` producing a
byte-reproducible US Letter landscape PDF; `use-or-lose calendar-pdf` CLI
subcommand (additive). Glyph atlas: `tools/render_atlas.py` (Pillow at build
time) -> committed `atlas_data.py`, `ATLAS_VERSION="1"`, `RENDERER_VERSION="1"`.
Packaging: `prepareBridgePython` allowlist gains report_data/report_format/
report_labels/seasonality/usage_comparison/render/*; pyproject includes
`useorlose.render*`. Lifecycle fixture ruled by the planner and generated by the
builder as `lifecycle-fixture/comp-lifecycle` (comp rows written
programmatically post-init; the CLI cannot express paid/expiration rows).

Coder gate fixes: MCP parity updated deliberately (calendar-pdf exposed as an
unclassified full-access tool; new fingerprint `eeaa2fbd...`, tool_count 35,
parameter_count 327); read_api/charting label re-exports (holiday short code is
now `H` not `Hol`, recorded as difference 9); `row08_host_bridge.py` reconciled
to the landed `render_calendar_pdf(files, year, month, *, local_date, ...)`
signature; renderer and typed-result goldens re-captured and verified
byte-reproducible across two consecutive runs; lifecycle fixture regenerated
with the settled builder (digest `f4317245...`).

Gates: desktop `make check` green (1386 passed, 3 expected skips); targeted
renderer/data/mcp suites green (66 + 7); `:app:assembleDebug` +
`:app:testDebugUnitTest` green; generated bridge subset contains the full
render tree. The planning_gui worker flake appeared once and passed on re-run
(pre-existing Qt timing flake). Owner sign-off gate 1 (prototype PNGs + US
Letter calendar PDF review) is next; no Android screens are wired yet.


## Row 8 fixtures: analytics-history + YoY + dense-month landed; lifecycle deferred (December 7, 2026)

Four T-REP fixture families built through the official builder and
committed with manifests/digests: analytics-history-1/-6/-11 (totals
10/52/94 h, verified), yoy-comparison (openings 20/30 h, verified), and
dense-month (22 weekday entries with long comments). The lifecycle
fixture (comp matured lot) is deferred to the planner: the analyzer does
not resolve the fixture rows the way the minimal test payload does, and
lot semantics are an R3 seam.


## Row 8 renderer: planner plan landed, coder harness slice begun (December 7, 2026)

The planner delivered the shared-renderer implementation plan
(/tmp/opencode/renderer-plan.md, to be committed as a brief): 8A1 typed
report data (report_data.py, one snapshot + one effectiveness predicate,
family oracles ruled), 8A2 pure-stdlib renderer (src/useorlose/render/,
stored-DEFLATE PNG writer, DejaVu glyph atlas via tools/render_atlas.py,
US Letter calendar-pdf with --year/--month/--outputFile/--data-dir/
--first-weekday/--today), byte parity = identical bytes for typed result +
profile + renderer/asset versions, definition-equivalence against the
characterization goldens. Coder admission on issue/16-shared-renderer:
fixtures, CLI-surface tests, harness skeletons; R3 seams (oracle,
renderer, atlas, packaging, storage policy) are planner-owned.

First coder slice landed: test_gui_print_formatting pins US Letter (A4
dropped); tests/renderer_equivalence.py diff harness (self-tested);
tools/capture_report_results.py stub (activates when report_data lands);
android/bridge/tests/row08_host_bridge.py byte-parity driver skeleton;
the calendar-pdf CLI-surface test is pinned and skipped until 8A2 lands.


## CI now runs on every push to issue branches (#27, December 7, 2026)

After PR #24 opened red (the branch push carried no CI signal and the
local check could not see the CI-only environment assumption), the owner
chose to extend push-triggered CI: `ci.yml` and `android-ci.yml` now run
on `push: branches: [master, 'issue/**']` in addition to pull requests
(android-ci keeps its `paths` filters). New rule recorded in `AGENTS.md`:
the bot waits for the push checks to go green before opening the PR and
never opens a PR with a red required check; red push builds are fixed on
the branch before the PR exists. Merge still requires master's required
checks plus the owner's approving review.
## Issue #26 · Two decimal places everywhere; round-up that rounds up (December 7, 2026)

Owner directives: every user-facing hour shows two decimal places
("100.00", "2.50", "0.75"); the chart round-up helpers actually round up
(fractional values no longer floor: 100.5 → 110); at least two decimals
supported behind the scenes (no integer truncation; the time increment
remains a configurable float, 0.25 is only the default). Changed:
charting round_up helpers (ceiling-to-multiple), charting.format_hours,
the balance/comparison y-axis labels, read_api display lines
("A -2.00"), the month graphic _fmt, and Android
BalancePresentation.formatHours/formatDisplayLine. The fixture month
golden and the 21 capture artifacts were regenerated; 64+ Android test
literals, content descriptions and grid lines updated. Gates: desktop
1,378/3; Android 141 JVM + lint; connected sweeps green except the
documented environment-blocked popup test. Branch stacks on
`issue/5-analytics-reports-charts-share` (PR #24 must merge first).

## PR #24 CI failure fix: CLI-surface tests resolve entry points from the interpreter (December 7, 2026)

`tests/test_report_cli_surface.py` hard-coded `REPO/.venv/bin` for the
companion console scripts. That path only exists in a developer venv; the
CI workflow installs `-e ".[dev]"` into the runner Python, so all 14
CLI-surface cases failed on both `tests (ubuntu-latest)` and
`tests (windows-latest)` (FileNotFoundError on Windows, missing script on
Linux) while the local `make check` stayed green — the local check cannot
see CI-only environment assumptions. The tests now resolve the scripts
directory with `sysconfig.get_path("scripts")` and look each command up
with `shutil.which` (PATHEXT-aware for the Windows `.exe` launchers),
failing with a clear install message when a script is missing. Verified in
a fresh venv outside the repo that mirrors the CI install layout:
full `make check` — 1,378 passed / 3 skipped. Reminder: any test that
spawns an installed entry point must resolve it from the running
interpreter, never from a repo-relative `.venv`.

## Row 8 kickoff: approved spec folded, regression baselines begun (December 7, 2026)

The owner approved the one-renderer specification on #16 ("yes, and the
same thing for the image creation"), cross-approving Row 8 (#5): one
pure-stdlib renderer under `src/useorlose/` emits the chart PNGs and the
**US Letter** Calendar PDF; the PDF is CLI-generated (`calendar-pdf`, TBD
surface); desktop Save/Print uses the generated file (Qt QPrinter path
retired); Android shares the same bytes; wiki corrected at cutover. The
planner's patch plan folded all of this into the row-8 brief, the
acceptance cases (T-CAL-SHARE-01, T-REP-MONTH-01, T-REP-SHARE-01) and the
menu/PDF chapters, plus a four-net regression strategy (golden captures,
definition equivalence, CLI-surface contract, Android byte parity).

First net landed on `issue/5-analytics-reports-charts-share`:
`tests/test_charting_baseline.py` (27 cases) and
`tests/test_usage_and_sick_baseline.py` (10 cases) pin today's value
layer — tick rounding (including the 240→250 and 100.5→100 quirks),
date mapping, format_hours without suffix, canonical balance points,
ChartDimensions scaling, pixel transforms, cumulative-usage daily series
and planned-row warnings — captured from the current implementation
before any renderer change. The capture matrix is complete: 21 manifest entries, zero pending —
the six balance charts, seven yearly comparisons, the month PNG+SVG
(frozen clock), the five Qt analytics views (Seasonality, both
heatmaps, lifecycle summary, Cumulative) and the Calendar SVG->PDF at
US Letter landscape, each with SHA-256/size/dimensions/profile/generator
records. `tests/test_report_cli_surface.py` (14 cases) pins the
companion command names and flags. Full desktop check: 1,378 passed /
3 skipped.


## Issue #3 · Wiki user manuals replace bundled Help (December 6, 2026)

Owner directive: drop the offline bundled Help entirely and open the online
wiki manuals in the default browser, so the docs can be edited without a
source release. Entry URLs confirmed live: desktop (Windows + Linux) →
`wiki/Operator-Manual-Desktop`, Android → `wiki/Operator-Manual-Android`
(both HTTP 200 anonymously).

- Desktop: `OFFICIAL_USER_MANUAL_URL` in `project_info.py`; the Calendar
  GUI's "Help Contents" becomes "User Manual (online)" opening the URL in
  the browser with a failure message that shows the URL; the Analytics GUI
  and What-if Planner "Help..." actions do the same. Removed:
  `help/useorlose-calendar-help.html`, `useorlose_analytics/help.html` and
  `help_view.py`, and the pyproject data-file entry. The About dialog and
  the Leave Abbreviations action are unchanged (not manual content).
- Android: `HelpScreen` now offers "Open the user manual" (ACTION_VIEW to
  the Android manual, tag `help_manual`); a launch failure shows the URL.
  The offline help cards and the project-website button are removed; the
  INTERNET permission is already held for the OPM lookup.
- Tests: desktop menu/URL/failure-message tests, the DOC-015 rewrite, and
  the Analytics/planner help tests now assert the wiki URL; Android
  walkthrough and DataSettings tests assert the new Help screen. The
  T-NAV-MENU-01 spec text that referenced the Help markers section needs a
  planner pass to match (flagged in the PR).
## Issue #20 · Restore basis decisions (December 6, 2026)

Per the owner's direction on #20, a same-year backup whose ledger basis
(opening balances, accrual rates, dates, pay periods) differs from the
stored year no longer hard-blocks the Android restore. The shared planner
gains an opt-in `basis_decisions` mode (planner design doc committed as
`android/implementation/briefs/restore-basis-decisions.md`); only the
Android bridge opts in, so CLI/desktop behavior and no-resolution restore
tokens stay byte-identical. The review screen asks per year: Replace this
year / Merge backup's records (offered only when dates and pay periods
match; keeps the stored basis authoritative and imports only the backup's
new user-entered records) / Skip this year. Replace resolutions require an
explicit confirm before publish; nothing publishes without the reviewed
generation + token + I04 path. Desktop and connected suites green except
the pre-existing environment-blocked force-balance RestoreFlowTest case.


## Bot identity and GitHub Flow live (December 6, 2026)

The contributor model is now operational. `joshua-guthrie-bot` (machine
account, "Joshua Guthrie's AI Worker") is a **Write** collaborator on the
repository; its PAT sits in the system keyring and `push: true` is verified.
The owner's account is fully logged out of this machine, so the AI cannot
approve, merge, or administer as the owner — approval is the owner's click,
in the browser.

Merged today: PR #9 (Android CI workflow + `ci.yml` triggers narrowed to
`master`; planner-approved brief `android-ci.md`, clean-room verified 125
tests, QA `android/qa/reports/ci-android.md`, passdown
`android/implementation/passdowns/android-ci.md`) and PR #10 (issue and PR
templates, brief `contributor-templates.md`). Issue #13 records the working
rules in `AGENTS.md` (bot identity, approve-to-merge flow, release
ownership).

Remaining: owner approves and merges PR #13 (the first bot-authored PR),
sets branch protection on `master` (PR required, one approving review,
the four status checks named above in AGENTS.md), then the planner-owned
contributor wiki page + root README link, then the product work from
issue #11 (duplicate of #12 — one should be closed).

## GitHub Flow adoption and Android CI (December 6, 2026)

Owner adopted the issue → branch → PR → approve → merge workflow; `master`
remains the single default branch (stale local `main` deleted; `ci.yml`
triggers narrowed to `master`; `distribution.yml` stays untouched). `gh` CLI
is authenticated as `joshua-guthrie` with `repo`/`workflow` scopes, so the
AI pushes branches, comments on issues, and opens PRs — but never merges or
pushes `master`; the owner approves and merges every PR.

New `.github/workflows/android-ci.yml` (issue #7, brief
`android/implementation/briefs/android-ci.md`, planner APPROVED): one job
`android (build, test, lint)` on `ubuntu-latest` — Temurin JDK 21, Python 3.13,
bare venv (the row-6 parity test runs `python -I` isolated; no packages
needed), `gradle/actions/setup-gradle@v4` caching, then the gradle trio with
the venv on PATH. Path-filtered to `android/**`, `src/useorlose/**`, and the
workflow itself. Clean-room verification (worktree `/tmp/opencode/issue-7`
from `adf04c7`): 125 tests / 0 failures, lint clean, BUILD SUCCESSFUL.
QA: `android/qa/reports/ci-android.md`; passdown:
`android/implementation/passdowns/android-ci.md`.

Remaining: owner merges the PR and registers `android (build, test, lint)`
plus the desktop CI checks in branch protection on `master`; planner
independent review before merge; issue #8 (issue/PR templates) next; then the
planner-owned contributor wiki page + root README link.

Caution: local `master` carries two unpushed commits and dirty WIP (calendar
screens, rollover, cross_year, a test) predating this change — intentionally
left untouched; new work branches from `origin/master`.
## Issue sweep round 2: #6 and #4 fixed, #3/#5 recommended (December 6, 2026)

- **#6 poor error message.** The Carryover review screen showed the raw
  core text "MANUAL_BOUNDARY: Only linked carryover years can be
  reconciled; manual ancestry remains independent". Owner directive: one
  plain-language wording everywhere. `cross_year.py` now raises "This leave
  year was set up with its own starting balances, not a carryover from the
  previous year, so it can't be reconciled with it. Its starting balances
  stay independent and can be corrected individually." — the same string
  flows to CLI, MCP, desktop GUI and Android (bridge sync). `rollover`
  status prints "not linked (set up with its own starting balances)".
  REC-019 pins the wording. No Android-side mapping needed (single source).
- **#4 numeric keyboards.** Decimal keyboard on every numeric-only field:
  setup accruals/openings/targets, day add/edit hours, history corrected
  hours, maintenance hours, Preferences caps/increment/accrual rows. Clock
  times, dates, categories, comments and reasons stay alphanumeric; no
  negative sign (no field permits negatives). Verification via the touched
  connected suites (keyboard types are not directly assertable in Compose).
- **#3 wiki Help and #5 Analytics: recommendations only, no code** (owner
  wants to discuss first). #3: wiki already has Operator-Manual-Android and
  Operator-Manual-Desktop pages, so all three Help surfaces can link them
  (Android ACTION_VIEW button in HelpScreen; desktop Help menu entry);
  open decisions: replace vs augment bundled desktop Help, and copy
  (planner-owned). #5: the desktop-style Analytics family (Seasonality,
  heatmaps, lifecycle, cumulative, balance charts) is the approved Row 8
  work — not missing menu items; today's phone Reports has summary, monthly
  usage, heatmap count, Month report and Year-over-year. See the row-8
  brief's "How to reach analytics today".

## Device issue sweep: GitHub #1 and #2 resolved (December 6, 2026)

The owner's device-testing issues are fixed in the working tree (commit
pending next message). Scope and evidence:

- **#2 Bottom Button Placement (hard rule).** The tab bar applied no
  navigation-bar insets, so the Calendar/Reports/Settings labels sat under
  the OS navigation controls. `UseOrLoseBottomBar` now pads its row with
  `navigationBarsPadding()`, and the Scaffold content padding grows with
  the bar, so no screen content sits behind it either. Enforcement: the new
  `BottomControlsStayAboveSystemNavTest` walks Calendar, Day, Reports,
  Month report, Settings and every maintenance route (Force Balance,
  Expirations, Parental, Preferences, Data check, Repair, Help) and asserts
  the tabs and every visible clickable control stay entirely above the
  system navigation area; `FirstRunHidesTheTabBarTest` asserts the tab bar
  is hidden entirely on first run. Owner directive: no interactive control
  on any screen may be obscured by OS controls — this test is the gate.
- **#1 Initial Leave Year Setup Issues.**
  - First pay period starts is now a native date picker (reused
    `DatePickerField`), displayed as `MMM d, yyyy`; no more typed dates.
  - **OPM defaults now come from OPM.gov (owner directive, Dec 6).** The
    app no longer relies on the offline-only assumption: it gained the
    INTERNET permission (used solely for this lookup) and fetches OPM's
    "Leave Year Beginning and Ending Dates" fact sheet through the **shared
    core** — new `src/useorlose/opm_leave_year.py` reuses the existing
    `validation.sanitize_url` + `network.read_bounded` machinery the CLI's
    holiday ICS download uses, exposed to the phone as a new
    `opm_leave_year_start` function on the creation bridge (the module and
    `network.py` are added to the `prepareBridgePython` sync list). Any
    failure — no network, timeout, page changes, a year not yet listed —
    fails silently and the locally computed standard calendar
    (`core/OpmSchedule`) stays. The note reads "Default start date and pay
    periods were retrieved from OPM.gov." only when the fetch actually
    succeeded; "…follow the OPM standard pay period calendar." when only
    the local computation applied; it disappears on any schedule edit and
    never shows for successor proposals. No new CLI subcommand was added;
    the shared function is available to the CLI for a future command.
  - The vague "Check the schedule fields." error is replaced with
    per-field messages ("Choose the first pay period start date.", "Enter
    valid hours per period.", "Enter valid nonnegative hours.") rendered
    under the offending field with the Material error state; the banner
    reads "Fix the highlighted fields to continue."
  - Calendar/Reports/Settings tabs are hidden while the system has no leave
    year (the owner's "Calendar Reports Settings" question); they return
    after the first year exists.
- **Gates.** Desktop `make check` green with the venv first on PATH
  (**1,311 passed / 3 skipped**, up from 1,291 with the new shared-core
  tests; note: `/usr/local/bin/use-or-lose` is an installed release binary
  without the newer CLI options, so the PATH-preferring GUI tests need
  `.venv/bin` first, as CI provides). Android `assembleDebug testDebugUnitTest
  lintDebug` green (135 JVM tests incl. `OpmLeaveYearLookup` scenarios,
  setup field-error/OPM-note tests, fresh/successor proposal tests).
  Connected run on `fedleave_test` (cold boot, owner's phone excluded via
  `ANDROID_SERIAL`): 12/12 green (setup flows, FirstRunHides, both hard-rule
  sweep tests, and the creation-bridge suite incl. the new
  `opm_leave_year_start` op). The shared-core parser is covered against the
  real OPM page structure (footnote row, first-cell-only date matching);
  Python tests mirror the `test_network_response_limits` bounded-download
  pattern. Emulator notes: `composeRule.waitUntil` reports timeouts through
  the rule on the UI thread, bypassing test-thread try/catch — the sweep
  uses a manual poll; the sweep is split into two tests to fit the
  RAM-limited AVD; the walkthrough's "Monthly usage" assert now waits
  first. GitHub issues get detailed closeout comments next; no push yet
  (owner authorization required).

## DeepSeek-only directive (December 5, 2026)

Image work while Sol is inactive runs on the new `image-deepseek` agent
(DeepSeek v4.1 Flash, read-only). When Sol is active again, image work
returns to Sol. Both rules are owner directives, recorded in `AGENTS.md`
and the agent files. Restart opencode to load the new agent.

Owner directive, in force until further notice: only DeepSeek models. The
`planner` agent now runs `deepseek/deepseek-v4-pro` (Sol 6.2 suspended; the
OpenAI 5-hour window checks are dormant), and the image agent's Sol vision
fallback is withdrawn. Restart opencode after this change for the new agent
models to load. Everything below stays as recorded.



## Selected-store removal · Sol handoff (December 5, 2026)

Sol implemented S/P and the live documentation on `66dd5b0` under the
[frozen removal brief](android/implementation/briefs/SC-legacy-removal.md).
The [owner decision](android/implementation/briefs/storage-compatibility-plan.md#owner-decision--december-5-legacy-fedleave-data-is-out-of-scope)
supersedes the earlier manual and automatic migration records below. SC1-GATE-09
is retired, not passed. SC4 archive, loose-file and exact-byte gates remain open.

Linux S/P verification: Ruff format/check, scoped mypy, `git diff --check`,
both installer syntax checks and byte comparison passed. Requested existing
suites: **290 passed, 2 failed**. Both MCP stdio round-trip cases reached the
Analytics smoke launch and failed on the old `Selection.warning` access (W).
The old adoption suite collected 77 cases; a representative case failed at
fixture setup on removed `WRITE_DENIAL` (T). Retained packaging cases: **22
passed, 1 deselected** (retired old-root ownership oracle). Scratch use of the
real v2 backend and CLI bound the first `init` and import, refused stale writes,
and allowed safe reads and external exports. A synthetic install and rerun
succeeded; a dangling foreign link was preserved and `current` was not activated.

Coder: land W and T against `Selection(path, default, session, write_error)`;
reuse the same mutable session across Calendar backend rebuilds and port SR-01–07.
Then rerun the MCP round trips and the integrated gates in the brief. Record
exact-candidate I19 QA and request fresh independent review. Native Windows,
Android, installed SC4 and release approval were not exercised in this slice.

## Owner decision · FedLeave data is out of scope (December 5, 2026)

“dealing with old data from the application when it was named fedleave is NOT a
requirement for this application”. This supersedes checkpoint 40, the manual
decision below, and the earlier automatic-move and warning rulings. Remove
detection, adoption, warnings and instructions; keep safety for the selected
store. SC1-GATE-09 is retired, not passed. SC4 retains archive, loose-file and
byte-parity verification, without a migration rehearsal.

[Frozen removal brief](android/implementation/briefs/SC-legacy-removal.md) on
`66dd5b0`: coder may start bounded Qt wiring and tests; Sol owns the storage/CLI
transport, installer and final docs. Planning only; no runtime change or release
approval.

## Code review findings fixed (December 5, 2026)

The full review (`docs/code-review-2026-12-05.md`, Fail at `b5eec3a`) is
fixed in `888d242`: CR-H01 (recovery journals now block conflicting saves
and restore exact bytes), CR-H02 (every reviewed Calendar save replays its
review identity), CR-H03 (backup exports require a destination outside the
data folder), CR-H04 (Windows setup restricts to an owned boundary),
CR-H05 (the increment applies to new/corrected records only, per the
owner), CR-M01 (forecast uses date-effective rates), CR-M02/CR-L01
(Android Preferences binds its displayed generation and shows the imported
policy), CR-M03 (validate is read-only without --apply), CR-M04
(selected-folder tests use the real leaf gate and export-identity cases),
CR-M05 (Distribution validates release identity before building). Gates:
desktop 1285 passed / 3 skipped, Android build/JVM/lint green, installer
scripts byte-identical. A fresh independent re-review is next; the
CR-H04 custom-destination question remains open for the owner.

## FedLeave legacy-data removal landed (December 5, 2026)

The owner decided legacy FedLeave data handling is not a requirement. The
planner landed the storage/transport/installer seams and docs; the coder
landed the Qt wiring and the test slice. Candidate `ac8ad74` (desktop
1270/3, Android green, installer scripts byte-identical, zero retired-symbol
hits): the app no longer detects, warns about, or relocates former-name
folders or adoption artifacts; selected-store safety (namespace gate,
`.useorlose.lock`, write identity binding) stays. SC1-GATE-09 is retired,
not passed. Remaining: native Windows evidence, the connected device run,
installed SC4, and the independent candidate review.

## Overnight implementation checkpoint (December 5, 2026)

Row 6 is implemented end to end and pushed:

- **Sol seams** (`168c794`, `d829df2`, `7804dd3`): `parental.check_parental_write`,
  the CLI/GUI preview-replay plumbing, the Android Add/Edit producers, and
  `accounting_settings.py` with the bridge `settings_view`/`settings_preview`
  ops and Gradle packaging.
- **6A-W** (`df780fb`, `76c522e`): Android EditingBridge/DayEdit wiring with
  the additional-FMLA question and exact-ID replay, Qt `edit_day` preview →
  review → replay, the host bridge transport (`Row06HostBridge` +
  `android/bridge/tests/row06_host_bridge.py`), and the desktop shared/parity/
  GUI test files.
- **6B-W** (`20d5afc`): the Preferences rewrite (shared view, per-path
  intents, review, config-only publish, `Use default`/`No cap`), bridge
  `AccountingSettingsRead`, JVM and desktop test files.
- **Terminology · Leave Category** (this commit): the full R0 copy
  allowlist — Android strings/bindings/bridge message, desktop Calendar
  (11), Analytics (28), Month graphic short headings, CLI (31), bundled
  Help (33), specs (30), mockup JSONs (22) with the 13 re-rendered boards —
  plus the named test gates. [QA](android/qa/reports/terminology-leave-category.md).

Gates at this checkpoint: desktop `make check` **1330 passed / 5 skipped**;
Android `prepareBridgePython testDebugUnitTest assembleDebug lintDebug
compileDebugAndroidTestKotlin` green. Copy audit: zero unresolved
user-facing hits (remaining matches are kept source comments/docstrings,
generated metadata and historical records). CI on the night's pushes is
fully green ([run 47504342060](https://github.com/joshua-guthrie/use-or-lose/actions/runs/47504342060)):
ubuntu 3m27s, quality 30s, windows 6m50s. One CI incident was fixed on the
way: the two real-backend GUI tests resolved the CLI via the repo venv path
that CI runners lack, and the missing-backend modal blocked the jobs; the
tests now resolve `use-or-lose` from the runner PATH (installed by the CI
`pip install -e .`) with the venv as a local fallback and skip when neither
exists.

**Still open:** the device run of the four terminology cases and the
6A/6B connected cases (DayEditFlowTest, MaintenanceFlowTest,
ExpirationsTerminologyTest), the image-agent visual comparisons (boards +
screens), the nine example recaptures, the independent review of row 6 and
the terminology candidate, 6C SC2/SC4 byte/interchange proof, and rows 7–9
(the row 8 prototype needs the owner to see the report screens). The
planner should also record the row-6 QA/passdown closeout in the row-6
brief and review the new terminology review file.

## Row 6 · 6A/6B bounded admission (December 5, 2026)

Sol froze the shared parental write and accounting settings contracts in the
[row 6 brief](android/implementation/briefs/row-06-parental-and-preferences.md#frozen-baseline-and-inputs).
[Checkpoint 41](android/specification/passdowns/41-row-06-6a-6b-admission-2026-12-05.md)
records the caller/fixture pins and gates. **6A-W and 6B-W are admitted for
wiring and tests only.** Test and UI work against fakes may start; real
integration waits for Sol to land and smoke-test the corresponding R3 shared
check and Python wire producer. Keep 6C actual handset/Windows bytes and
installed file exchange separate and Sol-owned. No open design decision for
the admitted slices; no production changes, tests run, or candidate approval
in this checkpoint. `git diff --check` is the documentation gate.

## Owner-requested operator manual wiki edits (December 5, 2026)

The owner asked for two changes to the operator manual wiki. Both are applied,
pushed to the wiki repository, and recorded in
`docs/operator-manual-specification.md` (Writing standard, CLI and Desktop
chapter rows, implementation record items 5 and 10).

1. **Defaults and overrides.** Every setting, option, path, or other choice a
   reader encounters must state its default, what keeping it does, when to
   change it, and — when the choice applies to one command only — that it is
   not remembered, with the consequence spelled out. The worked case is
   `--data-dir`, verified in `src/useorlose/config.py` to be per-command and
   never persisted (nothing writes it to config). The CLI manual and command
   reference now teach the platform defaults, the non-default situations, and
   the two-locations risk of omitting the argument later. The remaining task
   chapters were rechecked and already comply (`--pay-periods`,
   `--authoritative`, `--as-of`, `--show-transaction-ids`, `--merge`/
   `--overwrite`, MCP `--config`, Desktop cutoff and horizon defaults).
3. **Screenshot standards.** The owner added desktop capture rules, now in
   the specification (implementation record item 12): every major screen
   and each walkthrough step gets its own annotated capture (arrows or
   callouts where they help); all captures are light mode — never dark
   mode; open each capture immediately after taking it to confirm it is
   suitable; close any capture-only window or app as soon as the shot is
   taken and checked.
2. **No FedLeave.** No operator-facing wiki page mentions FedLeave; the
   manuals are written as if the product has always been Use or Lose. Removed
   from the CLI manual (upgrade section), Desktop manual (upgrade section and
   troubleshooting row), command reference (global note and adoption clause),
   and Admin-Manual-File-Locations. The released program itself is unchanged —
   its warning text and CLI help still describe the fedleave check; say the
   word if those in-app strings should be stripped too (that is a code and
   test change).

Wiki pushed: `60b3d81` (defaults teaching), `ea6efbe` (FedLeave removal).
Main-repository spec and passdown commit follows locally; pushing it awaits
owner authorization.

## User-visible fedleave rename backlog (December 5, 2026)

Owner-approved: rename the remaining user-visible "fedleave" references to
Use or Lose; internal identifiers (migration constants, lock file name,
`FEDLEAVE_*` env vars) stay for now. Tracked locations:

1. `src/useorlose/cli_app.py:230` — CLI `--help` "Notes on data directory"
   line naming the pre-rename fedleave directory.
2. `src/useorlose/default_store.py::_warning` — runtime adoption warning
   ("Default-store adoption: `<...>/fedleave` → `<...>`: ...").
3. `help/useorlose-calendar-help.html` lines 28, 105, 107 — stale old names
   (`fedleave carryover-reconcile`, `fedleaveMonthReportGraphic`, "set the
   fedleave executable path").
4. `help/about-useorlose-calendar.html` lines 14, 15, 17 — "fedleave backend
   bundle", the "I wrote fedleave ..." history line, "the fedleave
   executable".
5. `README.md:49` — the "Upgrading from FedLeave on desktop?" section with
   the manual migration steps.
6. `docs/MCP.md:416` — "MCP startup does not move desktop FedLeave data".

Items 1 and 3–6 landed in `a0a5199` (full desktop check 1307 passed / 5
skipped). Android user-visible strings are clean. `docs/ARCHITECTURE.md`'s
two historical references are developer-facing and stay.

**Sol ruling (December 5, 2026) — both decisions resolved:**

- **Adoption warning (item 2): Keep as-is.** Both concrete paths are useful;
  `fedleave` is the actual legacy directory name, not product branding.
  Hiding it makes the folder harder to identify. No SC1 wording or cutover
  behavior changes; no warning or ADOPT test edits needed.
- **Related `holidays` help:** Keep `--action generate|list|import-ics` with
  `--year YEAR` and require `--file` for `import-ics`. No `fetch`, `--source`,
  or runtime change. Checked `use-or-lose help` against `use-or-lose holidays
  --help` and the handler. For the audit commit, use the installed command
  name `use-or-lose` instead of `useorlose` in the three usage lines and two
  examples in the `HELP_TEXT` holidays block.
- **Sol follow-up — CLI help naming (R0):** Supersede the holidays-only naming scope: in `src/useorlose/cli_app.py` `HELP_TEXT`, replace every `useorlose` executable prefix with `use-or-lose` (including usage lines, examples, and inline commands), and set the banner to `use-or-lose — Federal leave and time tracker`. Leave paths, filenames, holidays syntax, and everything outside `HELP_TEXT` unchanged; coder applies only these mechanical substitutions.

## FedLeave name audit follow-up (December 5, 2026)

The owner asked for a full audit of the application and documentation for
the old name. All user-visible and current-doc references are now fixed and
pushed: the `HELP_TEXT` command prefix (`useorlose` → `use-or-lose` across
49 lines plus the banner), the `holidays` help synopsis (matches the
runtime `--action generate|list|import-ics`), the Makefile bundle echo, the
Gradle `rootProject.name` (`useorlose-android`), `installers/README.md`
(`use-or-lose-mcp`), stale `src/fedleave*` source paths in the
milestone-inputs/feature-parity/acceptance docs, and the stale
`github.com/joshua-guthrie/fedleave/issues/…` links (now `use-or-lose`).
Deliberately kept (classified in the commit): legacy folder and lock names
in migration docs/tests and the adoption warning (folder names are
required user information, per Sol), the pinned fixture manifests, the
`fedleave_test` AVD, the `FEDLEAVE_*` env vars, the archived-source path
`4ece606^:src/fedleave/locking.py`, and all historical records. Desktop
`make check` 1330/5 and Android JVM/assemble/lint green; CI green.

## Wiki review pass (night, December 5, 2026)

The owner asked for a full review of the wiki with the findings
implemented. Every page was checked against the supported 1.1.1 release
and the live CLI, all internal links and anchors (0 broken), all external
URLs (0 failures), and zero FedLeave references remain. Fixed and pushed
as wiki revision `8c16d9b` (recorded as specification implementation
record item 13):

- `holidays` is one command with `--action generate|list|import-ics`;
  the reference's subcommand synopses, the non-existent `fetch`, and the
  duplicated raw dumps were corrected, and the CLI manual's chapter 7
  examples now use the `--action` form (the old examples failed on the
  release).
- MCP catalog corrected against the release inventory: 33 tools in 1.1.1
  including `use_or_lose_version`, the `use-or-loose` alias, and
  `use_or_lose_help`; `use_or_lose_carryover_status` is master-only
  (arrives after 1.1.1).
- Admin pages: Android development status updated to the I01–I20 board
  plus rows 6–9/terminology; desktop suite count refreshed; three broken
  `docs/*` links pointed at the repository files; duplicate heading
  removed.
- Worked CLI examples replayed against the live CLI and verified
  (188.50 / 228.00 as of 2026-07-01, pay period 5 closing 146.50,
  `set-day` requires `--authoritative`, `correct --search-*`).

The desktop screenshot capture pass (the owner's denser annotated standard)
needs the 1.1.1 bundle; the host currently has 1.1.0 installed.
Installing 1.1.1 with the documented bootstrap and running the capture
pass is the next wiki item, then the remaining review of the Desktop
manual's GUI labels against the released bundle.

### Manual images integrated (night, December 5, 2026)

The prepared visual inventory from the December 4 draft session
(`.build/operator-wiki.srhdIA/`, which also holds the downloaded 1.1.1
Linux release bundle and its verified CLI/MCP evidence) is now in the
wiki (`063a704`): 7 CLI, 20 Desktop, and 2 MCP figures with captions,
alt text, and click-to-enlarge notes; `.dot` diagram sources and the
asset record are versioned alongside. Six captures were recaptured this
pass because the originals were unusable (loading screen on Cumulative
Usage, wrong tab for the Overtime/Comp/Credit view, mid-argument wraps
in the terminal capture); the new captures use the tagged 1.1.1 Qt
source with the released CLI and synthetic data. **Visual
re-verification of those six is pending the owner's review on GitHub.**
A stale hung capture process from the December 4 session was stopped.
The ROLLOUT's remaining publication checks (Windows captures and
installer shots, a named GUI MCP client, the remaining screenshot
states, new-reader trials, Android publication gates) are unchanged.

## Nightly resume plan (start after the Sol window resets, ~2 AM, December 6, 2026)

The owner answered every remediation question and authorized source pushes
(no release). Sol usage was exhausted for the night, so the planner-heavy
work below was parked until the window resets. Resume in this order:

1. **Row 6 admission complete** (checkpoint 41 above). Sol implements the
   R3 seams; coder 6A-W/6B-W wiring and tests follow the frozen brief.
2. Spawn the planner for the **terminology brief admission**
   (`android/implementation/briefs/terminology-leave-category.md`): the
   exact Leave Category string map across Android strings, desktop GUI,
   CLI text and docs is already scoped; admission unblocks the coder.
3. Coder then implements, in order: admitted row 6 wiring and tests (after
   the corresponding Sol seams), the Leave Category terminology change,
   then rows 7, 8 (owner reviews the report prototype screens before
   sign-off) and 9 as each admission lands.
4. No-Sol device work available any time: the two environment-blocked
   emulator tests from the overnight run
   (`DayEditFlowTest.addEntryOffersSickLeave…` popup input on the
   ANR-prone guest; `RestoreFlowTest.conflictingMergeBlocksPublication…`
   two force-balance bridge computations at nice 15) pass at full speed —
   re-run them at normal priority to close them out.
5. **Adoption warning resolved:** Keep unchanged (see backlog ruling above).
6. **Holidays help resolved:** Document the runtime form with the installed
   command name in the audit commit (see backlog ruling above).

State at stop: `master` pushed at `8f2e289`; GitHub CI green on the last
runs. All owner decisions are recorded in the row briefs' "Owner
decisions" sections. The logo is live on GitHub; the flip-flop logo polish
notes (navy wedge between the heels, flat-export margins) remain optional.

## Owner final decision: manual FedLeave desktop migration (December 5, 2026)

**Superseded.** The [later December 5 decision](#owner-decision--fedleave-data-is-out-of-scope-december-5-2026) removes this requirement. Retained as a historical record, not instructions.

The owner accepts that any legacy FedLeave desktop user must
[move their own files](android/implementation/briefs/storage-compatibility-plan.md#manual-desktop-procedure):
quit both versions and keep FedLeave closed; copy the whole store, rename the
original aside, verify years, entries and balances in Use or Lose, then delete
the original only on success. Preserve both copies if anything is wrong.

This supersedes November 30's automatic first-run move and checkpoint 40's
owner-only scope. No automatic migration code, wizard, installer migration or
maintenance tool. SC1-GATE-09 remains deferred and unproven; cutover stays
disabled on Linux and Windows. FedLeave is expected to retire well before
Android releases. No `com.westmouthbay.fedleave` build was installed; Android
has used `useorlose` from the start, so no rename migration applies to it.
SC4 documents and verifies the manual steps on disposable desktop profiles,
not an app feature. Other gates stand. [Checkpoint 40](android/specification/passdowns/40-sc1-owner-manual-migration-2026-12-04.md#owner-final-decision-december-5-2026).
Docs only; no release approval.

## Owner decisions on rows 6–9 and Leave Category (December 5, 2026)

The owner approved **Option 1** for all four rows. Execute in this order;
product approval is not coder admission or a candidate sign-off:

1. **[Row 6](android/implementation/briefs/row-06-parental-and-preferences.md#coder-admission) — bounded admission recorded.** Desktop behavior is the baseline: one shared save-time implementation used by desktop CLI, desktop GUI and Android bridge. Add desktop and Android unit tests. **Use default** deletes the cap override and shows the resulting default; **No cap** is separate where allowed; blank never resets. Sol owns both R3 seams and 6C SC2/SC4 device byte and installed interchange proof; coder owns admitted wiring and tests only. [Earlier source trace](android/specification/passdowns/38-row-06-shared-save-safeguards-2026-12-05.md).
2. **[Leave Category terminology](android/implementation/briefs/terminology-leave-category.md) — separate R0 copy task after row 6 and explicit admission.** Use **Leave Category** in user-facing labels and **leave category** in prose. No leave group, choose/edit group, or Leave Type copy. The brief names the combined edit-day wording and the legacy fixed-width Month graphic's **Category** exception. Apply to Android, desktop UI, CLI human text and current Help/docs/boards; keep internal names, flags and data formats. Sol owns Help/docs copy. Require Android string assertions, desktop/CLI tests and screenshot evidence.
3. **[Row 7](android/implementation/briefs/row-07-expirations-and-settings-data.md#owner-decisions-december-5-2026) — data safety, then display.** Approve each repair individually after showing exactly what changes; Check data announces the damaged leave year and offers recovery; extension needs a confirmation screen. Payroll is ordinary **Correct entry** on the exact row, with reason and review; no separate verification action or old entry shown. `T-DATA-PAYROLL-01` now follows that route, with the same ID and normal correction record, not proof of payroll verification. No notification/iCal/reminder delivery; keep Calendar notation and report thresholds. Offline holidays don't refresh and give no warning; keep a valid cache. Align earlier specs and mockups to the new scope before admitting 7A/7B/7C.
4. **[Row 8](android/implementation/briefs/row-08-reports-charts-and-share.md#owner-decisions-december-5-2026) — slices.** Shared stdlib core yields byte-identical report PNGs on Windows, Linux and Android; display reuse encouraged, not required. Add extensive regression unit tests. Sol prototypes first; the owner must see screens and reference graphics before sign-off. Old `ChartScreen` stays unreachable, then is deleted at cutover.
5. **[Row 9](android/implementation/briefs/row-09-calendar-lifecycle-and-walkthrough.md#owner-decisions-december-5-2026) — rollover, picker Back and integrated walkthrough.** Run the final walkthrough on an integrated candidate with the repaired upstream routes, real device and accessibility evidence.

[Checkpoint 39](android/specification/passdowns/39-owner-decisions-rows-06-09-2026-12-05.md).
No coder admissions, candidate verdicts, release approvals, or production
changes in this round. Sol budget untracked; no OpenAI usage-limit errors in
the last five hours.

## Windows storage-test CI repair (December 4, 2026)

Sol approved the [R0 CI repair](android/implementation/briefs/SC-windows-ci.md):
preserve byte-pinned fixture checkouts, emit LF from the fixture builder, use
POSIX test-map keys, and skip only the ADOPT harness self-check on Windows.
[Checkpoint 37](android/specification/passdowns/37-storage-windows-ci-2026-12-04.md)
records the scope. The coder implemented it as `2a0a6fa` on the remote base
`a3d8e7d` (the logo commit was parked on `logo/flip-flop-friday` so the fix
pushes alone): `.gitattributes` pins `android/qa/fixtures/**/*.json -text`,
the builder writes `newline="\n"`, the read-immutability test keys its maps
with `as_posix()`, and `test_harness_self_check` skips on Windows with the
SC1-GATE-09 reason.

Verification: focused suite 118 passed / 2 skipped; full
`QT_QPA_PLATFORM=offscreen make PYTHON=.venv/bin/python check` **1307 passed /
5 skipped**; the builder control reproduced `03e9e175…` and `d60bd8d0…`; a
fresh `core.autocrlf=true` clone keeps all 41 fixture JSONs byte-identical
(`-text`, `w/lf`) with only the builder checked out as text. Independent
review: **Pass, no findings**
([I19 review](android/reviews/code/I19.md#windows-ci-repair-follow-up-december-4-2026),
[QA](android/qa/reports/I19.md#windows-ci-repair-follow-up-december-4-2026)).
Pushed with owner authorization and closed green on
[CI run 47464276455](https://github.com/joshua-guthrie/use-or-lose/actions/runs/47464276455):
Windows 1244 passed / 68 skipped (the one intended new skip is the
SC1-GATE-09 harness self-check), Ubuntu and the quality job green.
SC1-GATE-09 and installed SC4 evidence stay separate.
## Logo adopted: Flip-Flop Friday (December 4, 2026)

The owner picked candidate 09 "Flip-Flop Friday" — the calendar with the
flip flops — as the Use or Lose logo and icon. The planner (Sol) produced
the final artwork and asset set in `assets/logo/` (square master with a
white keyline, 16–24 px optical variant, horizontal Space Grotesk lockup,
palette and file map) and replaced `assets/useorlose-logo.png` (1080×360
lockup), `assets/useorlose-icon-source.png` (1024²) and
`assets/use-or-lose-icon.ico` (16–256 px frames) in place. The coder wired
the Android adaptive launcher icon (sand `#FFF3DC` background and the
redrawn `ic_launcher_foreground.xml` vector, minSdk 26 so no legacy
mipmaps), updated the README banner alt text, and pointed the About dialog
at `qrc:/about-useorlose-calendar-logo` (the Python side already
registered that URI; the HTML still referenced the old fedleave one).

Checks: desktop `make check` **1307 passed / 5 skipped**; Android
assembleDebug, testDebugUnitTest and lintDebug green. The image agent's
visual pass over the master, lockup, Windows size sheet and emulated
launcher renders returned **PASS, no must-fix items**. Two non-blocking
polish notes for a future artwork touch: an isolated navy wedge between
the sandal heels (a dark speck at 48 px) and slightly tight margins on
flat bitmap exports — neither affects the shipped adaptive icon. Known
drift from the picked candidate, documented in
[assets/logo/README.md](assets/logo/README.md): coral instead of brick
red, navy straps on both sandals, a heavier bottom band and a 3+2 date
grid (the pair takes the last date's place).

The old logo is retired everywhere it shipped (README banner, desktop
About dialog, Qt/NSIS/manifest icon, Android launcher). No release was
cut; Distribution stays on demand.

## SC1 cutover exclusion design (December 4, 2026)

Sol completed [DD-SC1](android/specification/detailed-design/DD-SC1-cutover-exclusion.md):
require a real admission fence before moving a store; two quiet post-move
checks cannot exclude an archived writer. Linux and Windows cutover remain
blocked. See [checkpoint 36](android/specification/passdowns/36-sc1-cutover-exclusion-2026-12-04.md)
for the native proof dependencies and the optional owner decision on an offline
maintenance rollout. No production changes or commit.

## Logo candidate visual review (December 4, 2026)

The image agent reviewed both contact sheets against the concepts:
PASS 01/02/08/12 (01 noted as missing the umbrella handle; 12 flagged for a
minor defect alongside its strong silhouette), WEAK 03/04/05/06/07/09/10,
FAIL 11. Agent top-3: 02, 12, 01. The owner's pick remains the gate; the
chosen concept then goes through Sol for the final artwork, Android
launcher foreground/background, desktop PNG/ICO and README banner.

## Date-picker rollout complete (December 4, 2026)

The owner's "no typed dates" rule is now applied across the app. A shared
`DatePickerField` (calendar/DatePickerField.kt) opens the Android date
picker dialog and returns ISO dates converted in UTC (fixing a real
timezone bug where the selection shifted a day). Applied to: Change
accrual **Effective date**, **Force Balance** date, History **correction
date**, History **range start/end**, and the expiration **extension
date**. Labels dropped the "(YYYY-MM-DD)" hints. Device-verified:
MaintenanceFlowTest, HistoryFlowTest, HistoryEditableFlowTest all green
on the emulator (including the R3 out-of-year rejections driven through
the picker's year navigation and the 90 h/239 h delete review). Desktop
`make check` 1307/5; Android 108 JVM + assemble + lint green. The
rejected beach-umbrella logo iteration was discarded; the 12 committed
candidates under `assets/logo-candidates/` await the owner's pick.

## Overnight device run (December 3–4, 2026)

The owner approved source pushes (no release). The emulator ran pinned to
one host core at low priority (`taskset` + `nice 15`) — the AVD's
`hw.cpu.ncore=2` overrides the `-cores` flag, so the pin is applied to the
qemu process and all its threads after boot and re-applied after each
restart.

Device results on the throttled emulator:

- **MaintenanceFlowTest** — all green, now exercising the NEW Android date
  picker for the Force Balance and Change accrual date fields (owner bug
  report Screenshot_20261203_220431). The picker replaces typed
  YYYY-MM-DD; labels lost the format hint. Fixed a real timezone bug: the
  picker's UTC-midnight millis were converted through the device zone,
  shifting the date back a day (Jan 16 → Jan 15).
- **ShareLeaveYearFlowTest** — green. The app-level test that launched the
  system Sharesheet was removed (the Sharesheet service kills the app on
  this emulator — the long-standing receiver gate); a new screen-level
  test verifies the full preparation path with a recording handoff and
  asserts the attachment name, MIME and ledger bytes.
- **HistoryEditableFlowTest, HistoryFlowTest, HistoryOriginFlowTest,
  DayEditFlowTest (except addEntry), YearOverYearTest, ReportYearTest** —
  green with the hardened waits.
- **Environment-blocked on this device** (pass on healthy runs):
  `DayEditFlowTest.addEntryOffersSickLeave…` (popup input drops on the
  ANR-prone single-core guest) and
  `RestoreFlowTest.conflictingMergeBlocksPublication…` (two force-balance
  bridge computations plus the merge review exceed 5 minutes at nice 15;
  passes at full speed). Both stay in the suite for the healthy-device
  pass.

Logo: 12 vacation+calendar candidates committed under
`assets/logo-candidates/` with large and small contact sheets — **owner
picks one**. Analytics: the Charts screen has no reachable route; the
row-8 brief now requires shared byte-identical report PNGs (one
stdlib-only renderer in the shared core) and documents today's routes —
**owner approval pending**. Rows 6–9 briefs await owner review; the
wiki FedLeave corrections were pushed. Date-picker follow-ups for the
remaining typed date fields (History correction/range, expiration
extension) are on the todo list.

## Shared report PNGs (December 3, 2026)

Sol 6.2 traced the current phone taps and desktop renderers in [Row 8](android/implementation/briefs/row-08-reports-charts-and-share.md). The owner requires one PNG pipeline across Windows, Linux and Android; Compose and Qt stay distinct and display/share the same bytes. Next: owner review of the pure Python renderer and cutover timing, then a Sol-owned prototype and byte proof before admitting coder UI work. See [checkpoint 35](android/specification/passdowns/35-shared-report-pngs-2026-12-03.md). No code, tests, or commits; Sol budget untracked, no OpenAI usage-limit errors in the last five hours.

## Remediation briefs for owner review (December 3, 2026)

Read these in [disposition order](android/implementation/briefs/final-candidate-dispositions.md#repair-in-dependency-order):

1. [Row 6 · Parental leave and accounting preferences](android/implementation/briefs/row-06-parental-and-preferences.md) — The phone can save parental entries and rules the desktop would refuse, and file interchange still needs device proof.
2. [Row 7 · Expirations, Settings and Data](android/implementation/briefs/row-07-expirations-and-settings-data.md) — Deadline warnings don't appear, repairs can touch an unreviewed year, and some Settings and Data actions are missing or incomplete.
3. [Row 8 · Reports, charts and sharing](android/implementation/briefs/row-08-reports-charts-and-share.md) — Reports are missing routes and exact results, and shared files can be wrong, incomplete or replaced.
4. [Row 9 · Calendar rollover, Back and the full menu walkthrough](android/implementation/briefs/row-09-calendar-lifecycle-and-walkthrough.md) — Today can stay on yesterday, the picker arrow doesn't fully cancel, and the final menu and Back paths haven't all been proved.

Sol budget check: no tracked percentage on this route; no OpenAI usage-limit
errors in the last five hours. Planning only: no code or test changes, no new
candidate verdicts. Next: owner review of the recommendations and named
sign-offs, then Sol pins each starting revision, fixtures and checks before
admitting its bounded work. The integrated row 9 walkthrough follows the
repaired Settings and Reports routes.

## D2 fixes landed (December 3, 2026)

Every finding from the December 2 independent review is fixed on `master`
(coder slices committed after the planner-owned fixes):

- **I09-02-D2-01** — History initializes once per retained back-stack
  entry (`beginForEntry` entry guard): rotation and return keep the draft
  and reviewed generation.
- **I09-03-D2-01/02** — PPL/FMLA date and direction changes are locked in
  the form and the bridge until I12-01 (`PARENTAL_FIELD_LOCKED`); direction
  choices reload with the row on a stale refresh and are revalidated
  against the reviewed generation before save.
- **I09-R3-D2-01** — canonical stored bounds and explicit-blank rejection
  landed planner-led (core/CLI); Android rejects a blank date field.
- **SC1-D2-01** — inherited GUI children revalidate the durable intent and
  legacy identity under the namespace lock before every mutation; the
  probe case now refuses the write and preserves both stores. Cutover
  stays disabled (SC1-GATE-09 unchanged).
- **SC3-D2-01…04** — strict nullable wire decode, navigation/cancel locked
  during publication, full review identity compared on apply, published
  generation ID checked, acknowledgment screen consumes system Back.
- **SLY-D2-01…06** — launch bound to the live route, failed handoff clears
  for Retry, cache work off the main thread, canonical-year filtering,
  saveable Settings scroll for return focus.

Verification after the fixes: desktop `make check` **1307 passed / 5
skipped**; Android **108 JVM** tests, debug assembly, lint and androidTest
compilation green. Device sweeps, visual/accessibility evidence, SC1
native exclusion proof, Sharesheet receivers and installed Linux/Windows +
handset SC4 evidence remain owner/device-gated.

## Planner-owned follow-up (December 3, 2026)

- **I09-R3-D2-01 (shared core and CLI):** supplied corrections now require
  canonical stored bounds. Explicit empty or whitespace CLI dates fail on
  preview and apply without changing ledger bytes; omission still works.
  Android UI remediation and candidate-bound device checks are separate.
- **SC1-D2-01 (desktop):** inherited Calendar writes validate the selected
  parent, durable intent, legacy root and new root under the namespace gate.
  Real CLI children refused stale identities/intent without touching supplied
  stores, allowed safe reads, and wrote successfully when protection matched.
  Older backends cannot dispatch the guarded write. This does not clear
  SC1-GATE-09; `_require_cutover_proof` and the Windows native proof gate stay.
- Linux working tree, not committed: `QT_QPA_PLATFORM=offscreen make
  PYTHON=.venv/bin/python check` passed (Ruff, scoped mypy, **1,307 passed / 5
  skipped**). No new Android, native Windows or installed release verdict.

## Independent review of the December 2 candidates

December 2, 2026 · Sol 6.2 · `master` source `451af1f`. Sol budget was
untracked on the ChatGPT route; no OpenAI usage-limit errors in the last five
hours. Review was source/host only. The emulator stayed off; no connected,
handset, visual, accessibility or receiver verdict was produced.

| Candidate | Verdict and host-side disposition | Open findings / next action |
| --- | --- | --- |
| [I09-02 / I09-03 / R3](android/reviews/code/I09.md#review-follow-up-december-2-2026), `74ebdf7` / `2572664` | **Fail** each for the residuals listed. Descriptive no-ID rows and stored-year origin links are in place. Ordinary correction and generation-bound two-cutoff delete pass host checks (90 h / 239 h); canonical inclusive endpoints and ordinary CLI preview/apply rejection pass for covered dates. | **I09-02-D2-01:** initialize the private route once per retained entry and preserve the live draft across rotation. **I09-03-D2-01/02:** gate changed PPL/FMLA date/direction in UI and bridge until I12-01, and bind/reset/reload options by reviewed row and generation, not keystroke. **I09-R3-D2-01:** reject noncanonical stored bounds and explicit blank date inputs while preserving omitted-date behavior. |
| [SC1 / I19-03](android/reviews/code/I19.md#review-follow-up-december-2-2026), `1df7d74` | **Fail** for the fallback handoff; **Blocked** for automatic cutover on both platforms. Pure path and CLI/GUI routing and Linux gated-preserve behavior checked. Archived lock waiter failure independently reproduced; keep the cutover guard in place. | **SC1-D2-01:** revalidate durable protection under the namespace lock for each inherited GUI mutation; retain fail-closed semantics and explicit/MCP bypass. **SC1-GATE-09:** Sol/owner native Linux and Windows exclusion/durability design and proof; a cooperating-client or rename-only result does not clear it. |
| [SC2 / I08-03](android/reviews/code/I08.md#review-follow-up-december-2-2026), `f2825ab` | **Pass host-side; Blocked for full acceptance.** Shared LF UTF-8 encoder, inner-file transport, independent literals and matching CLI/bridge bytes close the original discrepancy on host. No new code finding. | **I08-03** remains open for connected physical bytes, Windows LF and installed SC4; no codec change requested. |
| [SC3 / I17](android/reviews/code/I17.md#review-follow-up-december-2-2026), `232e3ce` + `fb2fa7c` | **Pass host-side for Python planner; Fail integrated.** Empty-only defaults and byte-exact unchanged spans/provenance pass. Coordinator verifies the actual pointer fingerprint without replay/rewrite; Kotlin bridge and UI completion still have defects. | **SC3-D2-01–04:** strict nullable typed wire/disclosure; guard all navigation during publish/verification; compare explicit inputs/metadata, request a fresh preview on mismatch and verify the published ID; consume system Back on acknowledgment. |
| [Share leave year / A6](android/reviews/code/share-leave-year.md), `451af1f` | **Fail.** Direct bridge export matched all three pinned fixture ledger hashes, and source provider/intent are appropriately scoped. The lifecycle, cache, retry, availability and accessibility contracts do not pass review. | **SLY-D2-01–06:** bind handoff/cancel to live resumed route, repair launch Retry, serialize and enforce cache retention/cleanup off-main, route recovery/Unavailable and filter eligible years, restore focus and frozen copy/semantics, and stage candidate-bound JVM/bridge and connected regressions. A6 is separate from SC4. |

Independent evidence: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q $(git ls-files 'tests/test_*.py')`
returned **1,258 passed / 5 skipped**. This is the tracked-only result, not
the 1,291/5 reported at intake. Gradle offline debug assembly, lint and
instrumentation APK assembly passed, and an explicit `:app:testDebugUnitTest --rerun`
passed **108 JVM tests**. The SC1 archived-lock ADOPT-09 focused run passed
six scratch tests (including the expected exclusion failure). I09 QA's
earlier **121/123** AVD run remains historical: Share backup Sharesheet ANR
and an intermittent Add-entry input-injection test; it is not a December 2
integrated device pass. SC0 recovery/Restore base ancestry was confirmed; I04's
never-installed old-package case remains closed, not the same-package release checks.

**Handoff:** coder takes the bounded History and A6 UI/state/test fixes and
the admitted SC3 Kotlin wiring/coverage against the cited contracts. Keep
correction-date/core and parental policy, default-store protection/native proof,
and Restore publication/identity requirements Sol-led; request review before
expanding those seams. The detailed tables specify fixes, regressions and exact
source locations. Rerun affected tracked host checks and offer a new pinned
candidate for independent review. No production code, tests or fixtures were
changed in this review.

**Still owner/device gated:** candidate-bound connected sweeps for History/R3
and the storage/Share/Restore regressions; fresh visual comparisons, large text
and TalkBack; real Sharesheet receiver evidence for Share backup and A6 (A6
email save plus another advertised target and actual round trip); SC1 native
Linux/Windows proof; and SC4 installed Linux/Windows desktop + handset
end-to-end archive and test-only raw-ledger exchanges (both directions, hashes,
accounting, historical versions and upgrade), plus the separate signed Android
same-package update/reinstall gates. No host-only result substitutes for these.

## Share leave year intake and R2 admission (December 2, 2026)

A6 is schedulable and the coder slice is admitted on post-SC2 base
`fb2fa7c50f7ddca8445616bacc26efef2907b4bf`, with shared codec ancestor
`f2825ab0cfba5ad793c0e6f5f871aa133160e8ef`. See the
[frozen contract and assignment](android/implementation/briefs/share-leave-year.md#contract-and-admission--december-2-2026),
[annotated boards and navigation](android/specification/chapters/03-reports-data/03-03-data-and-settings-screens.md#share-leave-year),
and [acceptance 01–03](android/specification/verification/acceptance-tests.md#share-leave-year-acceptance).
The read-only codec comparison matched all three pinned Calendar/History
ledger hashes. Intake changed no production code, tests, or fixtures; the
emulator stays off. Sol budget was untracked on this route, with no usage-limit
errors reported in the last five hours.

**Next (coder / DeepSeek):** start `ShareLeaveYearViewModel` and its JVM cases
against a typed read callback matching `MaintenanceRead.leaveYearExport` and
fake opener/attachment dependencies; wire the Data row, picker, states,
strings, navigation and one-shot chooser. Stage `ShareLeaveYearFlowTest` for the later
device run. Sol retains the new Python bridge operation and Kotlin adapter,
FileProvider declaration, and independent review. Integrate the live path
after that seam lands; do not change store/Restore/Share backup/PDF behavior.
Host candidate checks, device/handset and installed round-trip evidence remain
pending. No owner sub-decision blocks this slice; it is not an SC4 prerequisite.

## Storage plan SC3 planner handoff (December 2, 2026)

SC3's Python planner and maintenance bridge are in the working tree on
`f2825ab`, uncommitted. See the [runnable handoff](android/implementation/briefs/storage-compatibility-plan.md#sc3-runnable-handoff--december-2-2026)
for the exact review/write hashes and completion types, admitted Kotlin seams,
and annotated `settings-restore` screen spec. The Android UI still needs the
opt-in and single-use verification wiring. Nonvisual plumbing is bounded by
that handoff; review the editable board and render before wiring presentation.
No emulator/connected tests, Kotlin changes, or release acceptance in this slice.

## Storage plan SC2 landed (December 2, 2026)

SC2 Option A is implemented and committed: one physical encoder
(`useorlose.storage.dump_store_json` — insertion order, two-space indent,
ASCII escapes, finite numbers only, one terminal LF) used by the desktop
atomic writer AND the Android creation/editing/maintenance/repair bridge
writes; Kotlin carries the inner text unchanged. Byte oracles and CLI-file
comparisons pass, including edits to old CRLF ledgers; no fixture or golden
rebased, Calendar keeps `03e9e175…`. See the
[SC2 handoff](android/implementation/briefs/storage-compatibility-plan.md#sc2-runnable-handoff--december-2-2026)
for the literal outputs and device rerun list. Verified: desktop
`make check` 1212 passed / 5 skipped; Android clean assembly, 94 JVM tests
and lint green; instrumentation APK built but device cases rerun once the
emulator is on (creation/editing, History, maintenance, repair, Restore,
private store). SC3 Restore raw-span/provenance and the acknowledgment
screen, SC4 interchange, independent review, and SC1 native exclusion
remain open.

## Storage plan SC1 landed (December 2, 2026)

SC1 (desktop default-directory adoption) is a runnable desktop candidate
(planner-led). `make check` 1188 passed / 5 skipped; the adoption suite is
65 passed + 2 intentional Windows-only skips; Android JVM stays 94.

What landed: the pure platform parent resolver (`default_data_parent`),
`src/useorlose/default_store.py` (the adoption service: select → protect →
switch → resume/retire with a durable identity-bound intent journal, no
link-following, `renameat2(RENAME_NOREPLACE)` moves, scaffold displacement
and private cleanup), the CLI hook in `locking.py::LockedCommand.invoke`
(metadata-only entries bypass; every default-store command adopts; explicit
and MCP paths bypass; fallback write denial), and the Calendar/Analytics
GUI selection with visible warnings and session/env propagation to backend
subprocesses. PATH-01…08, ADOPT-01…08 and the Linux native-process cases
run through the coder's hash/barrier seams.

**Release gate — automatic cutover is BLOCKED on both platforms.** The
native proof found a real exclusion failure: an archived (pre-rename)
writer that waited on `.fedleave.lock` resumed on the moved inode and
recreated `fedleave` by pathname. Per the frozen contract, unproven
exclusion is a release blocker: production preserves legacy, warns with
both paths and next steps, and permits fallback writes only after durable
protection (the intent marker). Windows additionally lacks a verified
native namespace backend. Closing the gate needs an R3-reviewed native
implementation plus CI/owner evidence for identity, handle sharing and
exclusion, no-clobber rename, and durability on Linux and Windows.

Next (Sol): decide the SC1 gate path (proven exclusion design) while the
coder starts the SC4 release-oracle controls when the releases/assets/source
revisions are pinned. SC2 (shared codec) follows a green SC1.

## Storage plan SC0/SC1 harness readiness (December 2, 2026)

SC0 is complete: the planner froze the contracts (`android/implementation/briefs/storage-compatibility-plan.md#sc0-contracts`),
updated the governing docs (`DD-I04-01`, I19/I16–I17 briefs, `docs/ARCHITECTURE.md`,
Android chapters 04.01/04.02/03.03) and recorded
`android/specification/passdowns/33-storage-compatibility-sc0-2026-12-02.md`.

The coder's SC1 scratch harnesses are in place and green (full `make check`
**1124 passed / 3 skipped**):

- `tests/test_config_default_data_dir.py` now pins the PATH-01…08 resolver
  table (platform/env/home precedence for Linux, Windows, Darwin and other
  non-Windows; explicit > MCP > default; resolution creates nothing). The
  current resolver satisfies the table, so the SC1 parent-resolver refactor
  cannot drift from it.
- `tests/test_default_store_adoption.py` provides the process
  hash-and-barrier seams for the ADOPT-09 native cases (tree SHA-256 by
  relative path; a subprocess holder mode that writes a payload, holds a
  leaf lock open and rendezvouses on a barrier) with a passing self-check.
- Native runner availability: **Linux native available on this host**;
  **Windows native proof unavailable locally** (must run on CI or the
  owner's Windows machine); macOS N/A per A3.

Next (Sol): SC1 production adoption lands planner-led against the frozen
contract; the coder then runs the ADOPT matrix through these seams plus the
Qt harness cases after admission.

## Storage plan SC0 control record (December 2, 2026)

The storage-compatibility plan is owner-approved (`6ce8e8b`). SC0
implementation-base checks and the coder-admissible control runs are done:

- Base verified: `c70c297` (I04 recovery), `a7020ce`/`4d1dbc9`/`66ab207`
  (reviewed I17 restore), `5f6dba8`/`f116265` (historical fixtures) are all
  ancestors of `master`.
- Focused desktop control suites: 155 passed
  (`test_android_historical_storage`, `test_config_default_data_dir`,
  `test_storage_safety`, `test_datastore_locking`,
  `test_leave_year_creation_carryover`, `test_carryover_status`,
  `test_read_api`, `test_export_import`, `test_import_merge`,
  `test_parental_properties`, `test_set_day`, `test_corrections`,
  `test_android_history_bridge`).
- Full `make check`: **1113 passed / 3 skipped** — now includes the new
  scratch-only control harness `tests/test_storage_read_immutability.py`
  (pinned fixture read sweeps through the shared facade, an import-plan
  preview, and a rejected out-of-year correction all leave on-disk bytes
  byte-identical).
- Android JVM: 94 passed.
- Pinned fixture tree digests re-verified in scratch (no regeneration):
  calendar-2026 `03e9e175…`, history-2027 `f888acc3…`,
  editable-day-2026 `372b4c72…`, calendar-markers `d60bd8d0…` — all match.

Next: SC0 planner freeze is complete; see the [closure passdown](android/specification/passdowns/33-storage-compatibility-sc0-2026-12-02.md)
and [admission table](android/implementation/briefs/storage-compatibility-plan.md#coder-admission--checkpoint-split-unchanged).
Coder starts the SC1 scratch-only PATH-01…08 and Qt/process hash/barrier
harness slice. Sol owns the SC1 production seams and Linux/Windows native
proof; later slices wait for their listed admissions. The emulator stays off
for the owner's work session.

## Owner decisions for the storage-compatibility plan (December 2, 2026)

The owner approved the
[storage-compatibility implementation plan](android/implementation/briefs/storage-compatibility-plan.md)
and answered the [brief sign-offs](android/implementation/briefs/storage-compatibility-plan.md#owner-sign-offs-answered-december-2-2026).
[Dated approval record](android/specification/passdowns/32-storage-compatibility-approved-2026-12-02.md)

Item 1 is historical; the [December 5 final decision](#owner-final-decision-manual-fedleave-desktop-migration-december-5-2026)
replaces automatic adoption with manual desktop migration.

1. **Default-path adoption trigger**: default-store CLI use (reads included)
   and the first ordinary default-store GUI session adopt before access.
   Metadata-only invocations do not adopt. Ordinary verified collisions keep
   new and remove old; empty/scaffold-only new allows adoption. Preserve and
   warn on failure or ambiguity, with durable legacy protection and fail-closed
   fallback writes if protection cannot be recorded. Native proof is a release gate.
2. **Legacy restore without a config**: stage blank-setup defaults in the
   Restore review. Only a verified apply that staged defaults shows a dedicated
   one-time **OK** acknowledgment screen with guidance to Settings → Preferences;
   a visit is not required. No persistence or replay. Unchanged imported content
   passes through verbatim and uncovered coverage stays unknown.
3. **Write serialization — Option A**: the Android bridge uses the same
   shared serializer as the desktop CLI for byte-identical LF writes on every
   platform, without rewriting old CRLF until normal edit. SC4 proves direct
   interchange by test-only extraction. The outbound Android
   [Share leave year](android/implementation/briefs/share-leave-year.md) action
   is approved separately; schedule it after SC2, outside SC0–SC4.
4. **Old Android package**: `com.westmouthbay.fedleave` was never installed
   anywhere — no cross-package transfer; item closed.

**Next step:** resume with [SC0](android/implementation/briefs/storage-compatibility-plan.md#sc0--freeze-the-contract-and-test-baseline).
Sol freezes the governing contracts and baseline. Coder can run the pinned
controls and prepare the admitted scratch-only hash/fixture harness without
touching production behavior. SC1–SC3 R3 behavior and the SC4 verdict remain
Sol-led. Approval is not candidate verification or release authorization.

## Android R3 correction-date validation (December 2, 2026)

The deferred shared-core date validation landed planner-led (Sol 6.2) on
top of the I09-02/03 remediation: `editing.validate_correction_date`
enforces the inclusive stored bounds (`DATE_OUTSIDE_LEAVE_YEAR` /
`LEAVE_YEAR_BOUNDS_UNAVAILABLE`, `field = "date"`), the CLI `correct`
applies the same check on `--preview` and apply (exit 2, ledger untouched),
and the Android correction form routes the error to its date input without
the machine-code prefix. Desktop `make check` 1108 passed / 3 skipped;
Android 94 JVM + debug assembly + lint + androidTest compilation green.
The emulator was turned off for the owner's work session, so the device
sweep for these candidates (including the new
`HistoryEditableFlowTest` out-of-year rejection and stored-year-end
acceptance cases) runs next session, alongside the still-open Sharesheet
receiver gate and the visual/accessibility/independent review evidence.
QA in `android/qa/reports/I09.md`.

## Android I09-02/I09-03 remediation (December 2, 2026)

The planner dispositions (recorded in the
[I09 brief](android/implementation/briefs/I09-history-and-corrections.md#remediation-dispositions-for-i09-02-and-i09-03-december-1-2026))
are implemented on the current `master` tip: descriptive mixed-review rows
with per-row correction through the private `HISTORY_ENTRY` route, origin
links for generated rows (expirations, force balance, carryover
reconciliation, accrual editor), the approved correction fields (date with
strict format check, direction via the Python adapter policy, the single
reason-as-comment field), and the reviewed two-cutoff delete balance
preview (90 h as of the entry date / 239 h at the stored year end on the
pinned Editable fixture) published from the exact previewed generation.

Checks: desktop `make check` 1096 passed / 3 skipped (5 new bridge
contract tests); Android 93 JVM + debug assembly + lint green; the device
sweep passes 121/123. `ReportYearTest` and `YearOverYearTest` were repaired
to publish proper generations (their hand-edits of the active generation
are correctly rejected as Recoverable by the I04 hardening), and the shared
test harness now dismisses the emulator's ANR dialogs at setUp/wait points.

Remaining: the **R3 shared-core correction-date validation** (out-of-year
rejection in `editing.correct_entry` + CLI preview/apply, with its device
and host boundary tests) stays a separately reviewable Sol-led change; the
**Sharesheet receiver gate** (`ShareBackupFlowTest` on-device) stays open
on this RAM-constrained emulator and needs a healthy host or handset run.
Fresh visual, accessibility and independent review evidence for the
changed flows is still pending. QA in
`android/qa/reports/I09.md`, passdown in
`android/implementation/passdowns/I09.md`.

## Agent routing and the Sol usage guardrail (December 1, 2026)

- The three project agents now switch automatically by task type (`.opencode/agents/`): `coder` (DeepSeek V4 Pro at max, default primary) spawns `planner` for design, architecture, milestone planning, brief approval, storage/accounting/R3 questions and independent review, and `image` for visual comparisons. `planner` is `mode: all` so the task tool can spawn it; its standing model is Sol 6.2 (`openai/gpt-6.2-sol`) at `xhigh`.
- The OpenAI 5-hour usage window is now guarded by the host-level **sol-guard** plugin (`~/.config/opencode/plugins/sol-guard/`, outside the repository), with a companion local proxy that tracks `x-ratelimit` headers for any traffic routed through it. Rules: warnings from 40% remaining and a hard stop at **20% remaining** when tracked data exists; regardless of tracking, OpenAI **usage-limit errors are the hard-stop signal** (finish at a good stopping point, write a dated passdown section in this file, commit locally, hand off to DeepSeek; Sol resumes automatically after the reset). The `sol_budget` tool reports the window; the emergency proxy override is `~/.local/share/opencode/sol-guard-override.json`. Only counters and timestamps are stored — never credentials.
- Monitoring note: opencode's ChatGPT-plan route talks to `chatgpt.com` directly (like codex) and is not observable by V1 plugins, so live remaining-percent tracking needs either the owner-approved TLS-intercept setup or the ChatGPT usage page; until then the guardrail enforces on usage-limit errors. The platform's `api.openai.com` credit state does not apply to Sol-through-opencode work.

## Product rename, repository migration, and 1.0.0 release (November 26, 2026)

- The application is renamed from FedLeave to **Use or Lose** everywhere user-visible (desktop windows/dialogs, CLI banners, PDF report title, Android label and wordmarks, mockup boards). Internal identifiers stay: the `fedleave` CLI command, the Python package, the `com.westmouthbay.fedleave` app ID, and the app-private data directory.
- The repository moved to **github.com/joshua-guthrie/use-or-lose**. History was migrated complete but with every installer binary and committed `dist/` build stripped (git 865 MB → 17 MB); the old repo was renamed `fedleave-deprecated` and stays until the owner moves the westmouthbay.com links, after which deleting it reclaims the account LFS quota (the installers were LFS objects).
- Desktop distribution is now **on demand**: the Distribution workflow runs only on `workflow_dispatch`; a release publishes desktop installers only (no Android artifacts) and commits just `installers/BUILD.txt`. No rolling beta channel; no binaries in git.
- **Release v1.0.0** ("Use or Lose 1.0.0", desktop only) is published on the new repo. The Android fixture parity source stays pinned to `7041ce9e` until the next parity pass re-verifies against v1.0.0.

## Internal identifier rename (November 26, 2026)

- The owner approved removing every FedLeave identifier, including internals (a third party already uses the FedLeave name). Desktop: the Python package is `useorlose` (`useorlose_gui`, `useorlose_analytics`, `useorlose_month_report_graphic`), the CLI command is `use-or-lose`, the MCP command is `use-or-lose-mcp` (tool prefix `use_or_lose_`), the install root is `/opt/use-or-lose`, data directories are `~/.local/share/use-or-lose` (Linux/macOS) and `%LOCALAPPDATA%\UseOrLose` (Windows), and the bundled executables/assets/examples/help pages follow. Android: application ID `com.westmouthbay.useorlose`, data dir `useorlose`, bridge modules `useorlose_probe`/`useorlose_creation`. The product site is `westmouthbay.com/UseOrLose-application/`. Version bumped to 1.1.0. Desktop make check and the full Android suite pass.
- Deliberately unchanged: the `fedleave_test` AVD name (dev tooling), the historical pinned fixture source `7041ce9e`, and historical records (docs/PASSDOWN-*, REFACTORING-118, android QA/review/passdown files).
- **Open item for Sol**: no data-directory migration was implemented — an existing install's data remains in the old `fedleave` directory while the new build looks in the renamed one. With no production users this is currently cosmetic; Sol should bless (or reject) an automatic first-run move before a 1.1.0 release.
- The MCP tool-name prefix change (`fedleave_*` → `use_or_lose_*`) is a breaking change for any saved MCP client tool references.

## Release 1.1.0 and Android I07 (November 26–27, 2026)

- **Use or Lose 1.1.0** is published on `joshua-guthrie/use-or-lose` — the first build with zero FedLeave identifiers. Desktop assets only (install.sh, Linux archive + checksum, Windows Setup exe + checksum). `installers/BUILD.txt` records `ea196b6`. The bootstrap defaults to 1.1.0 and the README links follow. The v1.0.0 release keeps its original-era `install.sh` (matched to its archive, which still holds the old binary names).
- **I07 (carryover)** is complete: the carryover preview delegates to the bundled `cross_year.derive_carryover` with a scope-swapped pure accrual writer; the setup flow gains the carryover choice and review (source card, openings, reductions, lots, warnings, 26/27 override); confirm re-derives with the fingerprint contract and publishes once with the source byte-identical. Pinned `carryover-2026` fixture built by the fixture builder (`--only carryover`). 51 JVM + 82 device tests and the visual loop pass. QA in `android/qa/reports/I07.md`, passdown in `android/implementation/passdowns/I07.md`.
- Next Android milestones: I08 (editor return after setup), then `YEAR-REC-01` reconciliation (needs the same device-safety review for `seed_accruals`/reconciliation paths).

## Android I08 (November 27, 2026)

- **I08 (day editing)** is complete: the editing bridge (`useorlose_editing`) mirrors the desktop set-day/add writes with pydantic-free rows and is parity-locked byte-for-byte against the CLI; the editor screens (group edit, save review with exact IDs, add entry), the draft-preserving back path, the uncovered-month empty grid (P-E6), and the editor resume after setup (`T-CAL-YEAR-02`) all pass. 56 JVM + 87 device tests green; the visual loop passes all three editor boards. QA in `android/qa/reports/I08.md`, passdown in `android/implementation/passdowns/I08.md`.
- Next Android milestone: I09 (history and corrections).

## Android I09 (November 28, 2026)

- **I09 (history and corrections)** is complete: the shared core owns correction/deletion (`editing.correct_entry`/`delete_entry`) and the read facade gained the inclusive `history` operation; the Android app delivers the Transactions route (menu entry, range editor, details, single-action correction and deletion) through the same shared core. The owner's standing rule is enforced everywhere: **transaction ids are internal and never rendered** — including retro-fixed I08 review copy, the desktop GUI columns/text, and the mockup boards. 60 JVM + 92 device tests green; all four history screens pass the visual loop; the desktop suite stays at 1077 passed / 3 skipped. QA in `android/qa/reports/I09.md`, passdown in `android/implementation/passdowns/I09.md`.
- Next Android milestone: I10 (reconciliation and adjustments), which also delivers the Android 02-02 warning card.

## Android I10 (November 28, 2026)

- **I10 (reconciliation and adjustments)** is complete: the shared core owns force-balance, accrual-change and starting-balance mutations (the CLI delegates to them); the Android app delivers the 02-02 warning card with acknowledgment, the reconciliation review, the two-step Force Balance flow, the accrual/starting-balance forms, the Settings maintenance entries, the menu Force Balance item, and the read-only year-end forecast on the balance card. 60 JVM + 96 device tests green; the warning card and the Force Balance form pass the visual loop; the desktop suite stays at 1077 passed / 3 skipped. QA in `android/qa/reports/I10.md`, passdown in `android/implementation/passdowns/I10.md`.
- Next Android milestone: I11 (expirations).

## Android I11 (November 28, 2026)

- **I11 (expirations)** is functionally complete: `editing.extend_expiring_lot` is the shared extension core (the CLI delegates to it), the facade gained the `expirations` read, and the Android app delivers the expiring-leave list and the extension review. Desktop 1077/3 and Android 60 JVM + 96 device green. QA in `android/qa/reports/I11.md`, passdown in `android/implementation/passdowns/I11.md`. The dedicated T-EXP fixtures, the visual pass and the once-per-date reminder ride with the next pass/I18.
- Next Android milestone: I12 (parental and accounting preferences).

## Android I12 (November 29, 2026)

- **I12 (parental and accounting preferences)** is functionally complete: the parental details screen (windows + FMLA summary) and the accounting-preferences editor (carryover caps) ride the shared core; the PPL/FMLA confirmations stay core-enforced. Desktop 1077/3 and Android 60 JVM + 96 device green. QA in `android/qa/reports/I12.md`, passdown in `android/implementation/passdowns/I12.md`.
- Next Android milestone: I13 (initial report families).

## Android I13 (November 29, 2026)

- **I13 (initial report families)** is functionally complete: the shared facade gained the `reports` read (summary, monthly series, heatmap inputs) and the Android Reports tab renders the first families. Desktop 1077/3 and Android 60 JVM + 96 device green. QA in `android/qa/reports/I13.md`, passdown in `android/implementation/passdowns/I13.md`. The full report visuals and the Reports fixture ride with I14's pass.
- Next Android milestone: I14 (time series and lifecycle).

## Android I14 (November 29, 2026)

- **I14 (time series and lifecycle)** is functionally complete: the shared facade gained the `balance_series` and `cumulative_usage` reads, and the Android Charts screen renders the first time-series charts. Desktop 1077/3 and Android 60 JVM + 96 device green. QA in `android/qa/reports/I14.md`, passdown in `android/implementation/passdowns/I14.md`. The chart visual pass and the comp-lifecycle/history-fixture drills ride with the next pass.
- Next Android milestone: I15 (comparison and Android Share).

## Android I15 (November 29, 2026)

- **I15 (Comparison and Android Share)** is complete: the shared facade gained `month_report` and `year_over_year`; the Android Month report and Year-over-year screens render them; the Share stack (PDF/PNG renderer, FileProvider, native Sharesheet) serves the Month report and the Calendar toolbar. `cumulative_usage` now counts planned use (17 h, T-REP-CUM-01). Desktop 1080/3, Android 60 JVM + 101 device green. QA in `android/qa/reports/I15.md`, passdown in `android/implementation/passdowns/I15.md`.
- **CI repaired** (was red since I11): ruff format/lint/mypy drift, a duplicated broken `expiration_extend` CLI command, and the Windows README test's cp1252 `read_text` now fixed with explicit UTF-8.
- Next Android milestone: I16 (sharing lifecycle + the deferred visual compares).

## Android I16 (November 30, 2026)

- **I16 (Share backup)** is complete: the shared `build_archive` envelope serves both the desktop CLI and the Android facade op `export_backup`; the Android Settings Data section gains Share backup with the pre-handoff notice, five-copy retention, and the Sharesheet handoff. Desktop 1082/3, Android 60 JVM + 102 device green. QA in `android/qa/reports/I16.md`, passdown in `android/implementation/passdowns/I16.md`.
- Next Android milestone: I17 (Restore backup) over `useorlose.importing.plan_import`.

## Android I17 (November 30, 2026)

- **I17 (Restore backup)** is complete: the shared import planner runs on-device (restore_preview/restore_apply), the Restore review renders Merge/Replace with the conflict block, and the apply publishes stale-safe through the coordinator. Welcome and Settings both offer Restore backup. Desktop 1082/3, Android 60 JVM + 106 device green. QA in `android/qa/reports/I17.md`, passdown in `android/implementation/passdowns/I17.md`.
- Next Android milestone: I18 (remaining settings and Data: payroll/data checks, validation/repair, preferences, Help).

## Android I18 Phase 1 (November 30, 2026)

- **I18 Phase 1** is complete: the Data check (read-only validation), Help and about (offline content + external website), and the Preferences expansion (calendar display flags + reminder thresholds in the local prefs). Desktop 1082/3, Android 60 JVM + 109 device green. QA in `android/qa/reports/I18.md`, passdown in `android/implementation/passdowns/I18.md`.
- I18 Phase 2 remains: repair, reconcile entry, holiday regeneration, report-year.

## Android I18 Phase 2 (November 30, 2026)

- **I18 Phase 2** landed: the legacy-opening repair (T-DATA-REPAIR-01, idempotent + genuine-activity kept) and the Reports year selector (T-PREF-YEAR-01 core, ledger untouched). Desktop 1082/3, Android 60 JVM + 111 device green. QA updated in `android/qa/reports/I18.md`, passdown in `android/implementation/passdowns/I18.md`.
- Deferred: the reconcile-entry flow, offline holiday regeneration, and the remaining preference legibility checks.

## Android I19 (November 30, 2026)

- **I19 release rehearsal** recorded: the T-NAV-MENU-01 walkthrough test landed, and the automated sweep is 112 device + 60 JVM + desktop 1082/3 green. QA in `android/qa/reports/I19.md` (physical-handset, Windows-GUI and visual gates pending). I20 next.

## Android I20 (November 30, 2026)

- **I20**: the Play test-track release manifest DRAFT is at `android/deliverables/0.1.0-test-draft.md`. Publication remains owner-gated (nothing signed or uploaded). QA in `android/qa/reports/I20.md`, passdown in `android/implementation/passdowns/I20.md`. The Android milestone board I01-I20 is now at the owner-approval boundary.

## Storage compatibility policy (November 30, 2026)

The first-run move recorded below is historical and was superseded by the
[December 5 owner decision](#owner-final-decision-manual-fedleave-desktop-migration-december-5-2026).

- **Owner directive:** old installs must always keep working data — every new build must read data written by any older version, and the JSON outputs of the desktop app, the CLI, and Android must stay mutually compatible, in both directions.
- Already holds: leave-year files carry `schema_version: 1`; import archives are version-checked and the legacy single-year backup shape is normalized to v1; the void/superseded audit migration is idempotent on desktop and Android (T-DATA-REPAIR-01); Android writes are parity-locked byte-for-byte against the CLI and share the read facade, `build_archive` and the import planner.
- Gaps to close: (1) a declared storage-generation policy with historical-schema regression fixtures as a permanent test gate; (2) the 1.1.0 data-directory rename — the earlier "open item for Sol" is now owner-decided: migrate automatically on first run, moving a legacy `fedleave` data directory into the renamed location; (3) re-verify the Android fixture parity source against the current release.
- Routed to Sol: storage generations and restore are planner-owned surfaces; the next step is a storage-compatibility brief from the planner before any implementation.

## Release gates, owner testing and the full review (November 30, 2026)

- The owner will run the pre-release manual gates. The `fedleave_test` AVD already exists on this host (`/home/jlguthri/Android/Sdk`, pixel_5, API 36); stop the Gradle daemon before booting it (`./gradlew --stop`). Pending gates from I19: TalkBack, large text, airplane mode, Sharesheet receivers, the mockup visual compares and the Windows-GUI round trip.
- The owner requested a full code review by Sol 6.2 of the Android candidate at the I20 closeout. `android/reviews/code/` stops at I06, so I07–I20 have no reviews; the planner structures the review (per milestone or full candidate) against the final candidate. Caveat: `.opencode/agents/planner.md` still routes the planner to DeepSeek V4 Pro while the OpenAI Pro usage limit is exhausted — flip both model lines when usage resets, otherwise the review runs on DeepSeek, not Sol 6.2.
- The owner noted the I20 QA report contains nothing to review or approve; it is evidence-only and owner review applies to the release manifest at the publication gate. The report now says so.

## Independent Android final-candidate review (November 30, 2026)

The I07–I20 review backlog is complete and the I01–I06 files contain
supplements. All verdicts below apply to source revision `2fe230d` with the
documentation-only `6afb02e` closeout. The QA reports link to the new reviews.
The 60 Android JVM tests passed and lint reported zero errors. The desktop
sandbox run passed 1,078 tests with three skips and four MCP timeouts. The host
retry passed all 16 tests in the MCP protocol file. The I19 review records the
exact test and fixture scope. [Candidate verification](android/reviews/code/I19.md#candidate-verification)

| Milestone | Verdict | Finding IDs |
| --- | --- | --- |
| [I01](android/reviews/code/I01-01.md) | Blocked | I01-FC01 |
| [I02](android/reviews/code/I02.md) | Blocked | I02-FC01 |
| [I03](android/reviews/code/I03.md) | Fail | I03-FC01 |
| [I04](android/reviews/code/I04.md) | Fail | I04-FC01, I04-FC02 |
| [I05](android/reviews/code/I05-01.md) | Fail | I05-01-FC01, [I05-02-FC01](android/reviews/code/I05-02.md) (Blocked), [I05-03-FC01](android/reviews/code/I05-03.md) |
| [I06](android/reviews/code/I06.md) | Fail | I06-FC01 |
| [I07](android/reviews/code/I07.md) | Fail | I07-01 through I07-03 |
| [I08](android/reviews/code/I08.md) | Fail | I08-01 through I08-03 |
| [I09](android/reviews/code/I09.md) | Fail | I09-01 through I09-03 |
| [I10](android/reviews/code/I10.md) | Fail | I10-01, I10-02 |
| [I11](android/reviews/code/I11.md) | Fail | I11-01, I11-02 |
| [I12](android/reviews/code/I12.md) | Fail | I12-01, I12-02 |
| [I13](android/reviews/code/I13.md) | Fail | I13-01, I13-02 |
| [I14](android/reviews/code/I14.md) | Fail | I14-01, I14-02 |
| [I15](android/reviews/code/I15.md) | Fail | I15-01, I15-02 |
| [I16](android/reviews/code/I16.md) | Fail | I16-01, I16-02 |
| [I17](android/reviews/code/I17.md) | Fail | I17-01 through I17-04 |
| [I18](android/reviews/code/I18.md) | Fail | I18-01 through I18-03 |
| [I19](android/reviews/code/I19.md) | Fail | I19-01 through I19-03 |
| [I20](android/reviews/code/I20.md) | Blocked | I20-01, I20-02 |

**Resume with planner dispositions.** Start with shared accounting and
generation integrity (I04-FC01, I06-FC01, I07-03, I10-01/02), then backup and
restore (I16-01, I17-01 through I17-04) and the owner-directed legacy migration
(I19-03). Use the findings in each review for targeted regressions and the
scope revisions that need owner decisions. The handset, TalkBack, large-text,
airplane-mode, receiver, Linux and Windows GUI, signed update, 16 KB and
mockup evidence remain open. The Play test-track draft remains at the owner
gate. [Release rehearsal](android/reviews/code/I19.md) · [Manifest review](android/reviews/code/I20.md)

## Android remediation planning (December 1, 2026)

The planner dispositions map the original findings to ten repair and evidence
steps. The four leading briefs cover generation recovery, reviewed ledger
writes, backup and restore, and desktop upgrade and fixture parity. They pin
the reviewed source and the installed desktop reference independently.
[Finding dispositions and baseline](android/implementation/briefs/final-candidate-dispositions.md) ·
[Storage compatibility design](android/specification/detailed-design/DD-I04-01-storage-compatibility.md)

The baseline passed 128 focused desktop tests and 60 Android JVM tests.
A disposable compiled-coordinator probe confirmed I04-FC01. Removing one
ledger from a two-year generation leaves it marked Ready. A malformed
pointer then lets an ordinary null-base publish replace the active pointer
and purge the damaged directory. A separate desktop probe found both
historical years through the explicit legacy path and zero through the
current default, confirming I19-03. CLI archive interchange preserved the
synthetic two-year store in both directions with desktop release sources
1.0.0, 1.1.0 and 1.1.1.

Resume at [I04 recovery hardening](android/implementation/briefs/I04-recovery-hardening.md).
Add the verified-generation and recoverable-publish regressions first,
then wire the recovery state through the startup path. Follow the storage,
accounting and restore dependency order. The desktop activation exception,
first-use legacy restore config, physical write serialization, and prior
Android package inventory are the outstanding product decisions. The
original review verdicts still apply, and the release remains at the owner
gate.

## Android remediation implementation checkpoint (December 1, 2026)

Owner authorized the recovery implementation and continued work on approved
behavior. The five-hour window reached 20% during I07. This checkpoint
finishes the current carryover change and records the next unstarted unit.

| Candidate | Scope | Evidence |
| --- | --- | --- |
| `c70c297` | I04-FC01. Verify exact stored bytes and pointer schema, block ordinary writes during recovery, stage and flush before publication, and open a recovery route ahead of the standard app screens. | [I04 recovery follow-up](android/qa/reports/I04.md#i04-recovery-follow-up-december-1-2026) |
| `c95b0c3` | I06-FC01 and I10-02. Bind manual/Today setup and Force Balance to one reviewed generation and require another confirmation after a concurrent change. | [I06 follow-up](android/qa/reports/I06.md#reviewed-setup-follow-up-december-1-2026) · [I10 follow-up](android/qa/reports/I10.md#force-balance-follow-up-december-1-2026) |
| `3c53938` | I07-01/02/03. Carryover resolves full lineage through the shared CLI planner, defaults to the canonical schedule, and refreshes after an unrelated generation change. | [I07 follow-up](android/qa/reports/I07.md#carryover-follow-up-december-1-2026) |

**Resume with I10-01, full-chain reconciliation.** Extract a portable
planner from `src/useorlose/cross_year.py::reconciliation_plan`, following
the `creation_plan_from` pattern now used by I07. Keep desktop lock, journal
and CLI outputs in their existing adapter. Replace the separate Android
loop in `useorlose_maintenance.py`. Have each revised successor feed the
next, bind the displayed plan and confirmation to the same Android
generation, and publish only the reviewed write set. The two-successor
fixture must update 2027 and 2028 together, preserve the 2026 source and
genuine rows, and produce a no-op on repeat.
[Reviewed ledger writes brief](android/implementation/briefs/I06-I10-reviewed-ledger-writes.md#change-b--shared-carryover-and-reconciliation-planning)

I16 backup and I17 restore follow reconciliation. The desktop activation,
first-use legacy config, physical write serialization and Android
old-package inventory decisions are still recorded in the dispositions.
The emulator was left available for owner use. Fresh device, visual and
accessibility evidence and independent review remain pending for the
changed flows. Signing and release remain owner-gated.

## Android remediation after the five-hour reset (December 1, 2026)

`4f4970a` completes the implementation and host retest for I10-01. The
shared planner replaces the Android reconciliation loop and gives each
revised successor to the next step in the chain. The review shows openings
and lot changes, refreshes after either store race, and commits all reviewed
ledgers in one generation. Android and the CLI agree on the 230 h and 226 h
openings in the two-successor regression. The prior Desktop journal guard
also applies to carryover creation. The active owner emulator remained
available for interactive use. [I10 QA](android/qa/reports/I10.md#chain-reconciliation-follow-up-december-1-2026)

`84c598c` implements I16-01/02. Every confirmation exports the verified
generation and hands the Sharesheet a unique JSON attachment. Android host
checks passed. The installed receiver check remains open.
[I16 QA](android/qa/reports/I16.md#backup-handoff-follow-up-december-1-2026)

`a7020ce`, `4d1dbc9` and `66ab207` implement and host-test I17. The packaged
planner supports full-config restore on a blank store and against a current
generation. The app limits the selected stream, verifies UTF-8, and checks
the reviewed archive, write set and generation before publication. The
legacy no-config first-use policy is still pending. The real picker and
installed-round-trip gates remain open.
[I17 QA](android/qa/reports/I17.md#reviewed-restore-follow-up-december-1-2026)

`f116265` repairs I19 fixture regeneration in disposable output. The
historical compatibility manifest and tests pin the old store, bare
ledger, audit normalization, additive linked field and future-schema
rejection. Four archived sources reproduced all applicable fixture
hashes. The current CLI and three archived releases matched in both
directions. Desktop activation and prior Android package data remain open.
[I19 QA](android/qa/reports/I19.md#fixture-and-interchange-follow-up-december-1-2026)

## Android remediation cutoff (December 1, 2026)

The five-hour usage check reached 20% remaining while finishing I09-01.
The preceding reset section links the I10, I16, I17 and I19 changes and
their exact evidence. The most recent changes are below.

| Candidate | Scope | Evidence |
| --- | --- | --- |
| `c630b37` | I08-01/02. Add offers supported leave types and directions on empty and populated days. Group replacement preserves inactive rows. | [I08 QA](android/qa/reports/I08.md#day-editor-eligibility-follow-up-december-1-2026) |
| `caf13ad` | I09-01. Correction and deletion use the reviewed generation. A change refreshes the selected row and requires another confirmation. | [I09 QA](android/qa/reports/I09.md#reviewed-history-writes-follow-up-december-1-2026) |

Android host verification passed 81 JVM tests, debug assembly,
instrumentation compilation and lint on `caf13ad`. Full desktop
`make check` passed with 1,091 tests and 3 skips on the shared-core change
in `c630b37`.

**Resume with I09-02 and I09-03.** Use descriptive rows and internal keys
in mixed-group review. Connect each compatible row to individual correction
and each generated source to its relevant workflow. Add the approved
correction fields and reject dates outside the stored leave year. Show the
projected post-delete balance from the shared accounting core before
confirmation. Reuse the reviewed-generation guard for both paths.
[I09 findings](android/reviews/code/I09.md#findings) ·
[I09 brief](android/implementation/briefs/I09-history-and-corrections.md)

The pending decisions cover I08-03 physical serialization, first-use
legacy restore without settings, desktop default-directory activation and
prior Android package data. Preserve the installed-device, external
receiver, accessibility, visual and independent review gates. The
connected emulator was left available for the owner’s interactive use.
[Remediation order and decisions](android/implementation/briefs/final-candidate-dispositions.md)

## Where to resume

For storage compatibility, start at the
[December 2 approval and SC0 handoff](#owner-decisions-for-the-storage-compatibility-plan-december-2-2026).
The [December 1 Android remediation cutoff](#android-remediation-cutoff-december-1-2026)
records the prior implementation state; the December 2 entries above record
the History follow-up.

I05 is complete on `c1cd9fe` (specification v1.1): I05-01 typed bridge and state machine, I05-02 Calendar screens and markers with the owner's grid revision (uniform stretched cells, fixed-size grid text, manual Full list toggle, scroll instead of clip), and I05-03 balance detail and date selection. All Calendar acceptance cases (`T-CAL-BAL-01…08`, `T-CAL-NAV-01`, `T-CAL-MARK-01`, `T-CAL-MENU-01`) pass with QA, the mockup visual loop (captures embedded in the reports) and independent reviews recorded. I06, open or create a leave year, is complete on `a4c3be4`: the creation bridge reuses the pure core builders with a pydantic-free row mirror (parity-gated against the desktop CLI), the welcome/method/start-of-year/Today setup screens pass the three-iteration visual loop, and the publish/resume/stale/duplicate/recoverable guards are regression-tested. Next is I07, carryover, from the [I06 passdown](android/implementation/passdowns/I06.md) and the [I06 brief](android/implementation/briefs/I06-leave-year-setup.md). The brief's binding decisions P-D1…P-D6 are owner-reviewed; P-D4 landed on navigation-compose 2.9.8 (2.10.2 required AGP 9.1/compileSdk 37, recorded in the brief) and P-D6 extended the fixture builder with the marker fixture (digests `03e9e175…` and `d60bd8d0…`). I04's records: [I04 passdown](android/implementation/passdowns/I04.md) · [I04 brief](android/implementation/briefs/I04-private-store.md)

For orchestration work, start by preparing the OR01 offline pilot brief and selecting an enforceable Linux sandbox for its synthetic fixture. [Orchestration specification](android/specification/orchestration.md) · [Documentation checkpoint](android/specification/passdowns/28-orchestration-specification.md)

The owner approved scoping **Edit Day** to one selected group, with individual correction for incompatible rows. The updated rule, mockup and acceptance case are ready for the I08 brief. I17 can use the shared Python planner for Android Restore Merge. The dedicated CLI regressions cover competing forced balances in both compatible archive formats. [Decision and regression checkpoint](android/specification/passdowns/26-edit-day-and-merge-regression.md) · [Shared planner](src/fedleave/importing.py) · [Import issue](https://github.com/joshua-guthrie/fedleave/issues/152)

The owner selected the [Calendar main screen](android/specification/chapters/01-calendar/01-01-main-screen.md). The balance card previews eight values and opens a scrollable list with date controls. QA evidence for this path is required in I05. [Calendar balances passdown](android/specification/passdowns/16-calendar-balances.md)

The phone Calendar uses four [date markers](android/specification/chapters/01-calendar/01-04-date-markers.md), with full descriptions in day details and TalkBack. The date-marker chapter shows the actual-size glyphs and Settings Help contains their offline legend. [Marker artwork and Help checkpoint](android/specification/passdowns/24-calendar-marker-help.md) The desktop-equivalent shared PDF keeps its report legend. Tapping Calendar Share generates the PDF and passes it as an attachment to Android’s Sharesheet. Printing is outside Android scope. [PDF attachment checkpoint](android/specification/passdowns/19-pdf-attachment-sharing.md)

During new independent leave-year setup, choose balances at the start of the year or exact balances as of Today. The Today choice starts the preceding days in that year at zero and uses the normal accrual schedule going forward. [Today setup checkpoint](android/specification/passdowns/20-today-balances.md)

Analytics charts open a [full-screen landscape view](android/specification/chapters/03-reports-data/03-02-report-screens.md#full-screen-charts) when tapped. Back restores the previous report and its state. [Expanded chart checkpoint](android/specification/passdowns/21-full-screen-charts.md)

The [Analytics history mockups](android/specification/chapters/03-reports-data/03-02-report-screens.md#analytics-with-one-six-or-eleven-months) show one, six, and eleven months in Seasonality and Cumulative Usage. The [full-year Heatmap](android/specification/chapters/03-reports-data/03-02-report-screens.md#entire-leave-year-in-the-heatmap) shows every date at once in landscape and all months in a scrollable portrait view. [History checkpoint](android/specification/passdowns/22-analytics-history-mockups.md)

The Calendar menu offers [Force Balance](android/specification/chapters/01-calendar/01-06-force-balance.md). I10 adds the date, leave type, target and adjustment review to the shared maintenance workflow. [Force Balance checkpoint](android/specification/passdowns/23-force-balance-menu.md)

Close implementation milestones through the [QA gates and retest loop](android/specification/chapters/05-quality/05-02-quality-gates.md). Use the [QA report template](android/qa/reports/template.md) and link the separate AI review.

[Organization checkpoint](android/specification/passdowns/18-project-organization.md) records the chapter moves, review destinations, and smaller-model implementation briefs.

## Decisions to carry forward

- The version-controlled project root is `android/`. The specification, implementation briefs, QA reports, AI code reviews, and deliverables have defined locations. [Project organization](android/specification/chapters/07-organization/07-01-project-organization.md)
- The phone spec will account for each desktop capability and link every phone workflow to annotated mockups and acceptance tests. Kotlin, Compose, and Android Studio are the recommended starting point. The existing desktop CLI stays available through its callable core.
- Android Calendar should have one **Balances** panel. It opens at **As of today**. A date picker marks pay-period ends, and selecting a date updates the same panel. Show future dates as projections and include expandable earned and used details at pay-period close.
- Prompt from the task when Today or a deliberate future request needs a missing leave year. Preview before creating, resolve by stored dates, and suggest carryover from an eligible adjacent source. [Draft ledger requirements](android/specification/chapters/02-ledger/02-01-ledger-and-leave-years.md)
- Keep the desktop-compatible JSON store on the phone. **Restore backup** is the sole inbound file workflow. Use the Android Sharesheet for supported reports, images, and existing-format backups.
- Agent model routing (opencode, `.opencode/agents/`): `coder` runs DeepSeek V4 Pro and `image` runs DeepSeek Flash (vision), both at `max` effort; `coder` (the default primary) spawns `planner` and `image` by task type. `planner` runs Sol 6.2 (`openai/gpt-6.2-sol`) at `xhigh` for planning, architecture, review and other Sol-led work; the OpenAI 5-hour usage window is enforced automatically by the sol-guard proxy (hard stop at 20% remaining, warnings from 40%), and during an exhausted window the planner hands work to DeepSeek instead of flipping frontmatter lines. Vision fallback: if Flash cannot view images, re-run the image agent on `openai/gpt-6.2-sol` (subject to the same Sol window via `sol_budget`). The unspecified-agent default model is DeepSeek V4 Pro at `max` (project `opencode.json`).
- Treat 20% remaining in the five-hour window as the hard stop for new Sol work (warnings from 40%). At the stop, find a good stopping point, record a dated passdown section in the root `passdown.md`, make a local commit, and hand off to DeepSeek. Split large milestones by screen or behavior, and record a final checkpoint if the window ends mid-milestone.

## Previous plan publication

- Commit `79d782e` added the initial plan and established `untracked/security/` as the ignored local location for the consolidated report, findings, evidence, and review working files. The formerly tracked report remains in older Git history.
- The initial commit passed CI and Distribution and produced installer commit `12c2812`. GitHub served it from the latest stable release. [Initial Distribution](https://github.com/joshua-guthrie/fedleave/actions/runs/44658705158)
- Commit `7041ce9` added the balance-panel workflow. CI and Distribution passed. The latest stable release points to that source commit, identifies the build as `0.2.2.dev0+g7041ce9e`, and has five verified assets matching installer commit `80313ff`. Local `master` is synced. [Follow-up CI](https://github.com/joshua-guthrie/fedleave/actions/runs/44660654466) · [Follow-up Distribution](https://github.com/joshua-guthrie/fedleave/actions/runs/44660654707) · [Stable release](https://github.com/joshua-guthrie/fedleave/releases/latest)
- The usage check before final release verification showed 23% remaining in the five-hour window. The plan and its publication are complete.


## Operator manual wiki — initial draft published (December 5, 2026)

The owner directed the implementation worker (DeepSeek) to write the operator
manual wiki against `docs/operator-manual-specification.md` and to keep the
specification updated alongside wiki changes.

**Shipped (wiki repo `joshua-guthrie/use-or-lose.wiki`, `dbebcd1`):**

- `Operator-Manual-CLI.md` (10 chapters: terminal lesson, install/ledger, start
  a year, record/correct, balances/reports, year-end, PPL/FMLA, backup/move,
  JSON/scripting, troubleshooting) with all examples verified against the
  1.1.1 CLI on disposable data.
- `Operator-Manual-CLI-Command-Reference.md` — rebuilt from the installed
  executables' own help (all 34 command paths incl. activity, carryover-status,
  types, validate, holidays subcommands; the use-or-loose alias), corrected
  JSON-capability lists and exit codes, migrated JSON field reference plus new
  sections (init/set-day/snapshot/carryover-status/carryover-reconcile/years/
  compare-leave-balances/expirations/list/import-data), parsing examples.
- `Operator-Manual-Desktop.md` (8 chapters, exact menu/dialog labels verified
  in src/useorlose_gui), `Operator-Manual-Android.md` (in-development draft
  against candidate 0.1.0-test-draft, publication gates listed, Share leave
  year marked not-yet-verified), `Operator-Manual-MCP.md` (8 chapters,
  plain-language MCP/stdio, read-only practice path first).
- Home/_Sidebar reorganization into four manuals plus the administrator track;
  all ten migrated pages converted to pointer pages preserving URLs and former
  anchors; Admin-Manual-MCP-Administration links back to the operator manual.

**Shipped (main repo, `af392d1`):** the `user-guide-writing` skill
(`.opencode/skills/user-guide-writing/`, from skillmd.com/michsindlinger) wired
into the spec as the drafting standard; the spec's status line, Writing standard
section, terminology corrections (Leave Category), and the Implementation record
(nine numbered decisions); README documentation links updated.

**Terminology note:** desktop 1.1.1 still renders some "Leave Type" labels until
the terminology brief ships; the manuals use the standardized "Leave Category"
copy per the owner's ruling and the spec records the recheck obligation.

**Remaining:** the visual inventory (CLI/desktop/Android/MCP screenshot sets,
flowcharts, graphics, asset record), Windows/Linux light-mode capture passes,
new-reader trials, and publication checks 1–9. Capture rule for that phase:
open a window only to capture, confirm every image immediately after taking it,
and close the window when done.

## Contributor templates (December 6, 2026)

Issue #8 landed `.github/ISSUE_TEMPLATE/bug_report.md`,
`.github/ISSUE_TEMPLATE/feature_request.md`, and
`.github/pull_request_template.md` per the planner-approved brief
`android/implementation/briefs/contributor-templates.md` (markdown form
templates, labels `bug`/`enhancement`, minimal factual wording). Desktop
`ci.yml` runs on the templates PR (unfiltered, expected); Android CI does not
— `android-ci.yml` uses positive path filters that exclude these files (that
behavior is contingent on PR #9, issue #7, landing). The planner-owned
contributor wiki page and root README link follow this change so their wording
matches the templates.
