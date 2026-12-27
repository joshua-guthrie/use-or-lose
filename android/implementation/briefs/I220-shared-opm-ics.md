# I220 · Share the parser for the OPM holiday feed

## Assignment

[#220](https://github.com/joshua-guthrie/use-or-lose/issues/220) · CORE-010 ·
**R1**, bounded feed-to-rows deduplication. Security/download policy,
storage publication, packaging/toolchain changes are R3 and out of scope;
the planner/coordinator owns the one existing source-list edit below.
Design base `origin/release/1.4.1` at
`80cd238458bf2a9293be9c0f49d10eda37fb5a01`, excluding pending #240/#241.
If a prior merge lands first, rebase, re-pin and re-test against that tip.
Use the [handoff gate](../../specification/chapters/07-organization/07-03-design-and-implementation-handoffs.md).
Coordinate with [#239 (SEC-010)](https://github.com/joshua-guthrie/use-or-lose/issues/239):
do this parser move before #239's holiday-text changes where possible.
If #239 lands first, stop and re-pin preservation of its sanitizer at
both call sites. Do not implement sanitizer policy here. Reserve
`holidays.py` against #235 and #239; keep #238's generic import limits
separate. If #219 needs the bridge source list after all, serialize the
two issues rather than giving both workers the same reservation.

## Exact allowlist and contract

- `src/useorlose/opm_ics.py` (new): move the stdlib-only Android OPM
  `VEVENT` parsing into `parse_opm_holidays(bytes) -> dict[int, list[dict]]`.
  This is the canonical parser for both **OPM download** paths, not a
  new generic iCalendar reader. Preserve feed order within year, observed
  local calendar date (no timezone conversion), all nine row fields,
  `code="H"`, `source="opm_ics"`, `short_name=null`, `manual_override=false`.
  Handle CRLF/LF, space/tab folding, escaped text including newline, comma,
  semicolon and backslash, bare date, floating time, UTC `Z` and `TZID`
  date-times. Extract and validate the real Gregorian date/time; do
  not accept February 30 or leak raw source text in an error. Preserve
  Desktop's empty name/nullable description when fields are absent.
  Reject unusable calendar envelopes or malformed/missing event dates
  as `ValueError("Invalid holiday calendar data")`, without input echo.
  A well-formed calendar without a required year's events is still
  “no holidays”, not “invalid calendar”; `VERSION` need not exist for
  the existing minimal Android fixture. Do not add recurrence expansion
  or a new sanitization policy. Record the exact intentional differences
  for previously ignored or accepted malformed rows, or for forms
  (e.g. UTC time) that Android previously skipped.
- `src/useorlose/holidays.py::generate_opm_holidays`: use the canonical
  rows for the requested calendar year; keep `_parse_ics_payload`,
  `_parse_ics` and `import_ics` for **generic desktop file import**
  via `icalendar`, including the current sanitized failure. Keep desktop
  cache envelope, timestamp, selected-year behavior and no-holidays error.
- `android/bridge/src/useorlose_maintenance.py::_download_holidays` and
  replace `_parse_opm_ics` / `_unfold_ics` / `_unescape_ics_text` /
  `_split_ics_lines` / `_append_vevent` with the shared import. Keep
  `_current_holiday_years`, URL selection, year-file set, exact
  `holiday_cache/federal_holidays_YYYY.json` paths, `counts` and preview
  schema, `NO_HOLIDAYS` / `HOLIDAY_DOWNLOAD_FAILED` /
  `INVALID_HOLIDAY_CALENDAR` errors, no partial staging if a required
  year is missing, and Kotlin's existing confirmation/publish path.
  No new Kotlin production changes or bridge entry point.
- **Do not change either downloader.** Both must still call `sanitize_url`
  and `read_bounded` with the 30-second timeout and the **5,242,880-byte**
  cap on actual bytes, before any parsing, irrespective of
  `Content-Length`. No new network behavior, dependency or permission.
- `android/app/build.gradle.kts::prepareBridgePython`: planner/coordinator
  only (not coder), add precisely `include("opm_ics.py")`; no changes to
  versions, dependencies or packaging behavior. Attach this single-line
  sync edit to the issue worktree for build and candidate-bound proof.
- Tests: `tests/test_opm_ics_parity.py` (new),
  `tests/fixtures/opm-holiday-sample.ics` (new as below),
  `tests/test_holiday_download_security.py`,
  `android/app/src/test/java/com/westmouthbay/useorlose/core/HolidayDownloadBridgeTest.kt`.
  No production files beyond the allowlist, diagnostics containing
  private feed text, golden rewrites or published-cache migration.

## Oracle, focus and goldens

- Add `tests/fixtures/opm-holiday-sample.ics` with the following bytes
  (UTF-8/LF, final LF, folded line starts with **two spaces**),
  SHA-256 `e44301ca5f7f4a6e6ac6f4d2b75086f10d079eea27db3525c8ef89264a7bd768`.
  Also test CRLF and a tab-fold variant.

  ```ics
  BEGIN:VCALENDAR
  VERSION:2.0
  PRODID:-//Use or Lose test//EN
  BEGIN:VEVENT
  DTSTART;VALUE=DATE:20260101
  SUMMARY:New Year's Day
  DESCRIPTION:Notes\nA folded description that continues on the
    next line\, with a semicolon\; and a backslash\\.
  END:VEVENT
  BEGIN:VEVENT
  DTSTART:20260119T010000Z
  SUMMARY:Birthday of Martin Luther King\, Jr.
  END:VEVENT
  BEGIN:VEVENT
  DTSTART;TZID=America/New_York:20270101T003000
  SUMMARY:New Year's Day
  END:VEVENT
  END:VCALENDAR
  ```

- Stub both downloads with the **same bytes**, freeze timestamp to
  `2026-06-15T12:00:00`, and compare complete Desktop cache JSON to
  Android staged files in UTF-8 using the existing cache serializer.
  Expect **2** rows (Jan 1, Jan 19) for 2026, **1** for 2027 (Jan 1),
  no 2028 file even if it is stored as a later leave year, exact decoded
  names, identical three date fields and exact decoded description
  `Notes` + newline + `A folded description that continues on the next line, with a semicolon; and a backslash\.`.
  Compare old/new bytes also on the pre-existing all-day
  `HolidayDownloadBridgeTest.kt::icsFixture` (2026=2, 2027=1);
  new UTC case is an intentional old-Android delta, not a desktop delta.
  Use `android/qa/fixtures/calendar-2026/`, adjacent manifest,
  tree SHA `03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9`
  for real leave-year coverage (June 15, 2026 is in 2026 leave year,
  which spans 2026/2027). Use scratch files; preview and failures must
  leave all file digests and input JSON unchanged.
- Check valid empty/missing-required-year data (no partial output),
  malformed dates/envelope and missing DTSTART (one safe error, no
  echoed test marker), cache overwrite boundaries unchanged, and
  generic import still via `icalendar`. Probe bounded reads at exactly
  5,242,880 and at +1 with misleading/missing lengths: over-limit never
  reaches the parser and Android reports `HOLIDAY_DOWNLOAD_FAILED`.
  Existing disallowed URL checks remain green. No live network in QA.
  All existing cache, Calendar, report, and MCP goldens remain unchanged;
  report raw-byte comparison results rather than generating replacements.
- From root use `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
  tests/test_opm_ics_parity.py tests/test_holidays.py tests/test_holidays_import.py
  tests/test_holiday_download_security.py tests/test_mcp_policy.py`,
  then offscreen `make PYTHON=.venv/bin/python check`. From `android/`
  with Python 3.13 on PATH and `JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64`,
  `/tmp/opencode/build-wait.sh ./gradlew :app:assembleDebug :app:testDebugUnitTest
  :app:lintDebug`. `HolidayDownloadBridgeTest` must run against the
  synchronized bundle in isolated host Python and require no `icalendar`
  or desktop `holidays` package; keep the existing maintenance
  preview/publish JVM tests green. No screen or device behavior change.

## Handoff and issue comment

Record parser cases, exact byte comparisons, and Gradle bundle evidence
in `android/qa/reports/I220.md`; `android/implementation/passdowns/I220.md`
notes the sequencing with #239. `git diff --check <effective-base> HEAD`
and independent `android/reviews/code/I220.md` are pre-push gates.

> Brief: `android/implementation/briefs/I220-shared-opm-ics.md`.
> Pinned base: `80cd238458bf2a9293be9c0f49d10eda37fb5a01` (`release/1.4.1`).
> Desktop and Android will read the same OPM holiday feed the same way.
> The download limit and desktop file importer stay in place. Coordinate
> the holiday text cleanup with #239.
