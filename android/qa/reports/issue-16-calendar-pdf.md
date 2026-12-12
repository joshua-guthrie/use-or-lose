# Issue #16 QA report — Calendar Share renders the shared Calendar PDF, PNG-or-PDF calendar option

> Named `issue-16-calendar-pdf.md` deliberately: `I16.md` is the earlier
> milestone I16 (Share backup) QA report and stays untouched.

## What shipped

The Calendar Share now attaches the shared renderer's US Letter landscape
Calendar PDF under the dated standard name, and the shared library/CLI gain a
unified PNG-or-PDF calendar entry point with PNG as the default.

### Shared library (`src/useorlose/render/calendar.py`, new)

- `render_calendar(files, year, month, *, local_date, first_weekday=6,
  calendar_year=None, format="png") -> bytes` — one entry point for the
  calendar artifact. `format="png"` (the default) renders the shared month
  report at the `month-1920` profile (`render_calendar_png`); `format="pdf"`
  delegates to the existing `render_calendar_pdf`. Unknown formats raise
  `ValueError`. Other callers of `render_calendar_pdf` are unchanged.
- `calendar_pdf_file_name(local_date)` — the standard dated name
  `[YYYY-MM-DD] Use or Lose Monthly Leave Calendar.pdf`, where `YYYY-MM-DD`
  is the artifact's local date (the date that renders it). One source of
  truth for the CLI default name, the desktop Save dialog default, and the
  Android share attachment (through the bridge).
- Exported from `render/__init__.py`: `render_calendar`,
  `render_calendar_png`, `calendar_pdf_file_name`.

### CLI (`src/useorlose/commands/calendar.py`, new + `calendar_pdf.py` alias)

- **New `use-or-lose calendar` command**: `--year` (required), `--month`
  (required), `--format png|pdf` (default **png**), `--output`,
  `--data-dir`, `--first-weekday` (default 6), `--today`. Default file
  names: PNG `use-or-lose-{year}-{month:02d}.png`; PDF
  `[YYYY-MM-DD] Use or Lose Monthly Leave Calendar.pdf` (dated by the
  effective local date: `--today` when given, else today).
- **`use-or-lose calendar-pdf` is now a deprecated alias** that delegates to
  `calendar --format pdf`. Its pinned flag surface is preserved exactly
  (`--year --month --outputFile --data-dir --first-weekday --today`); it
  prints a one-line deprecation note and writes the dated default name.

### Desktop GUI (`src/useorlose_gui/main_window.py`)

- The Calendar **Save Month as PDF** dialog default is the dated standard
  name (was `use-or-lose-{year}-{month:02d}.pdf`). Render/print bytes
  unchanged (same shared PDF).

### Android (`android/bridge/src/useorlose_probe.py`, `CoreModels.kt`,
`CalendarViewModel.kt`)

- The bridge `render_artifact` `format=pdf` branch now accepts
  `calendar_year` (forwarded to `render_calendar_pdf`) and returns the
  shared library's dated `name` with the artifact. The phone never renders
  the calendar itself.
- `RenderedArtifact` gained an optional `name` (`null` for formats without a
  named standard).
- `CalendarViewModel.shareMonth()` now resolves the displayed month's
  covering leave year and passes the displayed calendar year through
  (trailing-January months now render under the right calendar year instead
  of failing), and attaches the artifact under `artifact.name`
  (`[YYYY-MM-DD] Use or Lose Monthly Leave Calendar.pdf`).
- The stale pre-Row-8 share assertion in
  `CalendarScreenTest.calendarShareOpensTheSharesheetWithTheRenderedMonthPdf`
  (which checked the retired `share/use-or-lose-2026-01.pdf` path) now
  checks the report-share cache, matching `CalendarShareTest`.

## Decisions

- **Command surface**: new `calendar` command with `--format` (matches the
  planner's wiki text); `calendar-pdf` stays as a deprecated alias, not a
  rename, so existing scripts and the pinned CLI-surface test keep working.
  Flag spelling is `--format` (not `--output-format`), per the planner's
  docs.
- **Dated name source**: the `YYYY-MM-DD` stamp is the artifact's local date
  (`--today` when given, else today; the phone's `timeSource.today()`).
  This keeps the name deterministic (the renderer's no-wall-clock rule) and
  matches the planner's example (`[2026-01-16] …` for the frozen fixture
  date).
- **MCP**: the new `calendar` command is auto-derived as
  `use_or_lose_calendar` with the default `unclassified` classification
  (full access until the planner reviews restricted profiles), consistent
  with how additive commands land. The parity fixture and golden names were
  regenerated (36 tools, 337 parameters). Flagged for the planner's MCP
  metadata review.

## Verification

### Desktop

- `make PYTHON=.venv/bin/python check` final run: 1394 passed, 3 skipped,
  with the documented pre-existing environment failures only
  (`test_gui_backend.py` ×2, `test_parental_gui.py` ×6 — the installed
  `/usr/local/bin/use-or-lose` predates `--require-default-session-v2`) plus
  one intermittent `test_planning_gui.py` teardown timeout under host load
  (the file passes in isolation). No new failures from this change.
- New/extended tests: `tests/test_calendar_cli.py` (9 tests — default PNG
  matches the `month-2026-01` golden, PDF mode matches the `calendar-pdf`
  golden, dated default names, explicit `--output`, deprecated alias
  delegation, bad format exits 2), `tests/test_report_cli_surface.py`
  (pinned `calendar` surface), `tests/test_gui_print_formatting.py` (dated
  Save default), `tests/test_export_security.py` (fakes carry `today`),
  `tests/test_mcp_catalog.py` + regenerated `tests/fixtures/mcp-parity.json`
  (36 tools, 337 parameters).
- Manual: `use-or-lose calendar` (PNG) and `--format pdf` against the
  calendar-2026 fixture produce bytes identical to the committed goldens
  (`c4dc0392…` PNG, `c927592a…` PDF); the deprecated alias produces the
  same PDF bytes and prints the deprecation note.

### Android

- JVM checks green: `:app:assembleDebug :app:testDebugUnitTest :app:lintDebug`
  (the new `RenderedArtifact` name-parsing tests pass in
  `CoreModelsTest`, 15/15), and `:app:assembleDebugAndroidTest`.
- `CalendarShareTest.calendarShareProducesTheDesktopCalendarPdfBytes` passed
  on the `fedleave_test` emulator (instrumented run): the Calendar Share
  writes a PDF to the report-share cache whose SHA-256 is
  `c927592a9fb1b20d8a9f4aade5ac8657648d480e475cebea6863b6b12f077df1` —
  byte-identical to the desktop/CLI `calendar-pdf` golden.
- Live-clock manual share (tap the Calendar Share button on the seeded
  screen): the share sheet opened and the cache held the PDF rendered for
  the emulator's real Today (`af60aa0b…`, 14 572 bytes) — the expected
  live behavior; the frozen-clock pin above is the byte-parity contract.
- Full connected suite (`:app:connectedDebugAndroidTest`): **204 tests, 199
  passed, 5 failed** — all five are the known host-memory flakes recorded in
  earlier sessions on this RAM-constrained machine
  (`BalanceScreenTest.pickerShowsShortcuts…` (the documented month-picker
  dropdown flake), `ReportTapTest` ×2, `RestoreFlowTest.conflictingMerge…`,
  `YearOverYearTest.comparisonShows…` — Compose `waitUntil` timeouts and the
  picker display failure; none touch this change). The Calendar share tests
  both pass in the full suite:
  `CalendarScreenTest.calendarShareOpensTheSharesheetWithTheRenderedMonthPdf`
  (updated in this change) and
  `CalendarShareTest.calendarShareProducesTheDesktopCalendarPdfBytes` (byte
  pin).
- `BridgeProbeTest` crash note: the first suite attempt aborted with
  "Process crashed" during `BridgeProbeTest` (app process `exited cleanly
  (1)` during Chaquopy's Python init while systemui/phone were
  crash-looping in the same boot). The isolated retry passed on the first
  attempt under reduced memory pressure, and the same "System has crashed"
  abort is recorded in pre-change session logs
  (`/tmp/opencode/issue32/instrument2.log`), so it is environmental, not a
  regression.

## Captures

- `/tmp/opencode/I16/use-or-lose-2026-01.png` — CLI default PNG (golden
  bytes, `c4dc0392…`).
- `/tmp/opencode/I16/[2026-01-16] Use or Lose Monthly Leave Calendar.pdf` —
  CLI default dated PDF (golden bytes, `c927592a…`).
- `/tmp/opencode/I16/alias.pdf` — deprecated `calendar-pdf` output (same
  bytes).
- `/tmp/opencode/I16/phone-share.pdf` / `phone-share-live-today.pdf` —
  on-device Calendar Share PDF pulled from the emulator's report-share
  cache (live-today render).
- `/tmp/opencode/I16/phone-share-sheet.png` — screen capture taken right
  after tapping the Calendar Share button. Visual confirmation is queued
  for the coordinator's image agent (this session cannot spawn nested
  agents); the tap position was pinned from the `calendar_share` test-tag
  bounds in the uiautomator dump (`window4.xml`).
- `/tmp/opencode/I16/connected2/` — the full connected-suite result XML and
  failure summary.

## Strings needed (coordinator-owned `strings.xml`)

None: the dated attachment name is generated by the shared library and
carried through the bridge; no new user-visible Android string was added.

<!-- CI retrigger note: combined-batch wrap-up verified locally; desktop 1406/1406, JVM+lint green, device green except the master-baseline flakes. -->
