# QA · Terminology — Leave Category

## Candidate

Base `20d5afc` (row 6A/6B-W completion). The R0 copy-only admission
(`android/implementation/briefs/terminology-leave-category.md`) pins the
exact substitutions; every production copy site in the allowlist is applied,
plus the named test gates and the mockup board re-renders.

## What changed

- **Android:** 6 resource values replaced, 2 new resources
  (`day_add_category_choose`, `day_add_direction_choose`), the two
  Add-entry prompt bindings in `DayEditScreen.kt`, and the bridge's
  `NO_EDITABLE_GROUP` message ("There are no editable entries for this
  leave category and direction."). No resource names, tags, Kotlin symbols,
  or route arguments changed.
- **Desktop Calendar:** all 11 copy sites (`Add Leave Category`, the
  `Leave Category` table headers, Force Balance field, replace-review
  paragraph, backend metadata error).
- **Desktop Analytics/Planner:** all 28 sites (`Leave Categories`
  heatmap/absence controls, `Leave Category` labels/tooltips, scenario and
  summary headers, the Help smoke assertion).
- **Month graphic:** the two pay-period header sites now use the short
  `Category` heading; the SVG/PNG balance and legend headings stay
  `Category` per the legacy rule.
- **CLI:** all 31 pinned help/output sites; the three presentation-wrapper
  rows in the table were vacuous at the integrated base (the core
  diagnostics live in `transaction_model.py`/`ledger.py`, which the
  admission forbids editing, and remain frozen).
- **Help:** 33 substitutions across the two bundled Help pages.
- **Specs/architecture:** all 30 pinned substitutions in the 12 files.
- **Mockups:** 22 text sites in the 8 JSON sources; the 13 named PNGs were
  re-rendered with the pinned renderer (no layout/font changes) and copied
  back.

## Copy audit

Case-insensitive scan for `leave (types?|groups?)`,
`(choose|edit) ... groups?` across `src/`, `android/app/src`, `help/`,
`docs/`, `android/specification/`: zero unresolved user-facing hits. The
remaining matches are classified non-copy: source docstrings the admission
explicitly keeps (`editing.py` group-semantics note, the `AbbreviationsDialog`
docstring), the `DayEditScreen.kt` source comment, generated
`use_or_lose.egg-info` metadata, the operator-manual specification's own
ruling note, and historical passdowns.

## Automated results

| Gate | Result |
| --- | --- |
| Desktop `QT_QPA_PLATFORM=offscreen make PYTHON=.venv/bin/python check` | **1330 passed, 5 skipped** |
| Android `prepareBridgePython testDebugUnitTest assembleDebug lintDebug compileDebugAndroidTestKotlin` | green (JVM suite includes the 6A/6B tests; lint 0 errors) |
| New `tests/test_leave_category_cli.py` (2 cases) | pass |
| New bridge copy case `test_no_editable_group_uses_leave_category_and_direction_copy` | pass |
| `tests/test_mcp_catalog.py` (fingerprint refreshed after the reviewed help-text change; tool/parameter counts and schemas unchanged) | 7 pass |
| `tests/test_starting_balance.py` (new diagnostic assertion) | pass |
| `tests/test_gui_day_edit_dialog.py` (Add Leave Category button copy) | pass |
| `tests/test_analytics_gui.py` (Seasonality tooltip + Leave Category label) | pass |
| `tests/test_usage_comparison_gui.py` (Leave Categories button) | pass |
| `tests/test_month_report_graphic.py` (+ PNG short-heading case) | 18 pass |
| Header updates in abbreviation/balance/pay-period/planning tests | pass |

Device cases updated for the candidate gate (not yet run): `DayEditFlowTest`
(add-form empty prompts via `day_add_type`), `MaintenanceFlowTest.maintenanceFormsShowLeaveCategory`,
`YearOverYearTest` (`Leave Category` selector copy), and the new
`ExpirationsTerminologyTest.nonextendableLotExplainsLeaveCategory`. All
androidTest sources compile.

## Remaining

- Device/emulator run of the four terminology cases (TalkBack + large-text
  pass included).
- Image-agent visual comparison of the 13 re-rendered boards and the
  desktop screens (before/after); the nine example recaptures need desktop
  and device captures from this candidate.
- Independent review in `android/reviews/code/terminology-leave-category.md`
  (planner-owned) and the operator-manual/wiki recheck against the released
  bundle (planner-owned).
