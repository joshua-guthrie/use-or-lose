# I18 · Remaining settings and Data

## Scope

The remaining Data and Settings screens: the Data check (validation) and
Help and about screens, the calendar-display preferences (flags, week
start, payday offset), the reminder thresholds, the legacy-opening repair,
and the reconcile-entry flow. Phased: Phase 1 lands the Data check, Help,
and the display/reminder preferences; Phase 2 lands the repair and the
reconcile entry.

## Decisions

- D1: the Data check is read-only and runs the shared
  `useorlose.ledger.validate_leave_year` per year plus the parental state
  check when PPL/FMLA rows exist; the Kotlin screen lists each problem with
  its year and a recovery path. Validation writes nothing.
- D2: Help and about is offline content: the abbreviations list, the four
  calendar marker glyphs with meanings, and the About block (version + the
  external project website action).
- D3: the calendar display choices (the four flags, week start, payday
  offset) and the expiration-reminder thresholds persist in a local
  `useorlose_prefs.json` under app-private storage — presentation settings
  stay outside the canonical store. `AppDependencies` loads them at create.
- D4: the reminder appears at most once per day per urgent lot (last-shown
  date stored with the threshold setting).
- D5: the repair and reconcile-entry cases land in Phase 2.

## Acceptance

- `T-DATA-VALIDATE-01`, `T-HELP-01` in Phase 1; `T-PREF-CAL-01` and
  `T-PREF-REM-01` in Phase 1; `T-DATA-REPAIR-01`, `T-DATA-PAYROLL-01`,
  `T-PREF-HOL-01`, `T-PREF-YEAR-01` in Phase 2.

## Files

- `android/bridge/src/useorlose_probe.py` — the `validate` op.
- Android: `DataScreen`/`DataViewModel`, `HelpScreen`, the Preferences
  expansion, `AppDependencies` prefs loading, strings, and device tests.
