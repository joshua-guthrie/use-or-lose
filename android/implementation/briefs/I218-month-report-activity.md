# I218 · Use the shared pay-period replay in the Month report

## Assignment

[#218](https://github.com/joshua-guthrie/use-or-lose/issues/218) · M-6 /
CORE-005 · **R3** (eligibility and displayed balances). Planner leads;
owner authorized planner implementation December 27, 2026. Effective
base `origin/release/1.4.1` at
`48082062685d4f3168a1250abd0aa3a6667cf5cf`, after #240/#241. The
manifest-listed store tree, January phone response and CLI month file
matched the oracles below on this base before implementation.
If a prior merge lands first, rebase to the new tip, re-pin and recheck all
oracles. Prerequisites: [I180](../../qa/reports/I180.md),
[I181](../../qa/reports/I181.md), [I184](../../qa/reports/I184.md) and
[handoff gate](../../specification/chapters/07-organization/07-03-design-and-implementation-handoffs.md).

## Allowlist and contract

- `src/useorlose/read_api.py::month_report` and a private month-only
  projection helper if needed. Read `pay_period`, `_snapshot`,
  `_parental_payload`, `_parental_stream_inputs`, then
  `src/useorlose/ledger.py::{resolve_accounting_activity,
  calculate_pay_period_activity,_movements_for_range}` as protected
  references. No ledger, expiry, parental, pay schedule, storage,
  `report_data.py`, bridge, Kotlin production, resource or export changes.
- Tests: `tests/test_read_api.py`,
  `tests/test_month_report_activity_parity.py` (new, including real
  `useorlose_probe.call`), and
  `android/app/src/androidTest/java/com/westmouthbay/useorlose/calendar/MonthReportShareTest.kt`
  (only a native regression if needed; keep existing checks).
- Preserve month validation and period membership: start lies in
  selected calendar year/month; count the **entire inclusive period**
  even when it ends next month. Preserve order, dates, number and
  `pay_period_pay_date` fallback. Today's balances are for the selected
  year at the injected local day, not the last period close.
- Resolve linked ancestry privately via `_snapshot(..., today=local_date)`.
  One `resolve_accounting_activity` stream with a horizon covering the
  last selected period close and Today (later of the two, Today alone
  if none); pass the injected day as `today`. Obtain parental evidence
  from `_parental_payload` / `_parental_stream_inputs` over the horizon,
  not by converting PPL raw rows to FMLA. Pass `activity=stream` to
  `calculate_pay_period_activity` for each selected period. Slice replay
  balances at period end and Today; never run `calculate_balances` per
  period or use raw rows as a second eligibility source. Reuse the
  ACCT-006 convention: period closing means available closing; no new
  rules, rounding, or assumptions about missing linked sources.
- Project bank Earned and Used from canonical `movements.earned` and
  `.used`, not from the compatibility increase/decrease rollup. This
  includes due automatic and restored credits, not opening mirrors,
  adjustments, worked hours, dispositions or availability-only loss.
  Tracking-only Used where not represented in movements comes from the
  modern activity `used` map (FMLA uses this map for explicit +
  canonically derived usage; don't add the explicit movement again).
  For PPL use the distinct-event `movements.ppl.used` and canonical
  earned grant movement, never sum overlapping windows' use/balances.
  Preserve numeric zero placeholders in this legacy DTO when a
  parental closing value is unavailable; for known FMLA capacity use
  the canonical parental balance **at that boundary**, not an hours-used
  tally or a later balance. Document that zero is a legacy encoding here,
  not a new parental eligibility decision. If supporting historical or
  future windows requires a rules change, return Blocked.
- Wire keys remain `year, month, periods, today`; rows remain
  `number, start, end, payday, earned, used, close`; ordered category-map
  shape and float representation remain stable. Missing source now
  follows the shared typed lineage error rather than displaying stale
  raw carryover. On statutory/sparse/net-movement examples only the
  replay-sourced values may change (examples below); list the exact
  affected JSON paths and before/after values in QA and in the issue for
  the owner. Any other delta, or any committed golden delta, stops for
  explicit owner approval of a revised brief (no re-pin in this slice).

## Oracle, focus and goldens

Use `android/qa/fixtures/calendar-2026/` and adjacent manifest, tree SHA
`03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9`,
`2026-01-16` America/New_York. The exact January `useorlose_probe.call`
response (UTF-8, no appended newline) SHA-256 at the base is
`71ca1d459fd649ed528383adfcfb106022c242aa914926b2a9956d5b10fe69d4`.
Require byte parity for it: PP1 Jan 11–24/pay Jan 30, annual **6/14/92**,
sick **4/0/24**, PP2 Jan 25–Feb 7/pay Feb 13, annual **6/3/95**, sick
**4/0/28**, Today **90/20**. The CLI `month` golden
`android/qa/golden/calendar-2026/month-2026-01.json`
(`54687fc80ce995cc7a9d116efc722863e0bc7ece66c93a6680a84dd489fa9842`)
is a *different route*: keep it, typed Month/Calendar outputs, PNG/PDF,
all other goldens and normalized MCP inventory byte-identical.

Synthetic cases (scratch copies; no fixture rewrite):

- Delete seeded annual/sick automatic rows from Calendar copy, preserve
  profile/config. PP1/2 and Today match seeded exactly; 6/4 post once
  at each period close. Add Feb 2 annual planned **2** to the same copy:
  PP2 used **5**, close **93**, still in January only; Today **90**.
  Denied, cancelled and void annual use **9** each do not change it.
- Reuse `e08_files` and `warn_files` in
  `tests/test_accounting_movement_parity.py`: Feb 7 loss belongs to Jan
  PP2; travel comp earned **0**, used **0**, close **0** for 8 forfeited.
  In `warn_files` the **comp** bank also has earned **0**, used **0**,
  close **0** in PP2, while its ledger still holds **8**.
  Stored and derived loss must not double count. Follow the existing
  24 h overtime-comp / 8 payout case: Used **0**, close **16**. Verify
  adjustment affects close only; starting mirror is not Earned.
- Use the ACCT-006 parental examples: genuine **8** PPL use contributes
  **8** PPL used and **8** derived FMLA once with overlapping windows;
  **464** unused expiry contributes **0** new Used/FMLA. Include one
  tracking absence and worked overtime to verify tracking is not a bank
  credit. Compare affected period fields to canonical pay-period
  activity on the same dates. Run linked/missing-source and empty-month
  cases; spy on one replay for a two-period month and no raw balance
  or transaction pass in the Month adapter. Compare Today before
  a future posting and after it; hash the input file map and compare
  raw bridge inputs before/after two reads and after errors.

From root: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
tests/test_read_api.py tests/test_month_report_activity_parity.py
tests/test_accounting_movement_parity.py tests/test_cross_year_lot_accounting.py
tests/test_month_command.py tests/test_report_data.py
tests/test_storage_read_immutability.py`, then offscreen
`make PYTHON=.venv/bin/python check`. From `android/` with Python 3.13
on PATH and `JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64`:
`/tmp/opencode/build-wait.sh ./gradlew :app:assembleDebug :app:testDebugUnitTest
:app:lintDebug`. Read `android/qa/flakes.md`, then
`ANDROID_SERIAL=emulator-5554 /tmp/opencode/emulator-run.sh
/tmp/opencode/build-wait.sh ./gradlew :app:connectedDebugAndroidTest
-Pandroid.testInstrumentationRunnerArguments.class=com.westmouthbay.useorlose.calendar.MonthReportShareTest`.
Expect exit 0, unchanged period-table layout and Share; no new screenshots
unless there is an approved display difference.

## Handoff and issue comment

`android/qa/reports/I218.md` records commands, base/candidate bytes,
case deltas and store hashes; `android/implementation/passdowns/I218.md`
records residuals. Independent planner verdict in
`android/reviews/code/I218.md`; no push without it and a clean
`git diff --check <effective-base> HEAD`.

> Brief: `android/implementation/briefs/I218-month-report-activity.md`.
> Pinned base: `48082062685d4f3168a1250abd0aa3a6667cf5cf` (`release/1.4.1`).
> The Month report will use the same pay-period rules as the main report.
> The January reference must stay byte-for-byte the same. We’ll show
> exactly which test values change for missing accruals or leave losses.
