# Issue #60 — Overtime missing from the Summary report

Date: 2026-12-10
Branch: `issue/60-summary-overtime` (worktree `../fedleave-60`, based on `origin/master` @ `350f6ba`)
Owner: planner (accounting/read surfaces)

## Root cause

`src/useorlose/read_api.py::reports` builds the I13 Summary totals. Its overtime
accumulator only counted `direction == "used"`:

```python
if direction == "used" and category == "overtime":
    overtime += hours
```

Overtime is never recorded with `direction == "used"` in this system. It is
exclusively `worked`:

- `commands/transactions.py::_direction_for_signed_day_value` maps positive
  overtime to `("worked", value)`.
- `wms_import.py` maps `OC/OS/OU/OX` to `("overtime", "worked")`.
- `report_data.py` lifecycle metrics list only `("overtime", "worked", "Overtime Worked")`.
- `cli_app.py` documents `--category overtime --worked 3`.

So the `overtime_hours` total was always `0.0`, even though the per-category
bucket (`categories.overtime.worked`) already accumulated the hours correctly.

## Fix

One-line correction in `read_api.py::reports`: count `worked` overtime instead
of `used`:

```python
if direction == "worked" and category == "overtime":
    overtime += hours
```

The per-category `worked` bucket and the other totals (`comp_hours`,
`credit_hours`, `physical_absence_hours`) are unchanged. No Android mapping
change is required: `SummaryReportScreen.kt` already reads
`totals.overtimeHours`, which now carries the correct value.

## Tests

Added to `tests/test_read_api.py`:

- `test_reports_totals_count_worked_overtime` — a 7.0 h worked-overtime ledger
  yields `totals.overtime_hours == 7.0`, and `categories.overtime.worked == 7.0`.
- `test_reports_overtime_total_is_zero_without_worked_overtime` — no overtime
  rows yields `0.0`.

## Verification

- `PYTHONPATH=$PWD/src QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q tests/test_read_api.py` — 22 passed.
- `PYTHONPATH=$PWD/src make PYTHON=.venv/bin/python quality` — format-check, lint, mypy all pass.
- Full desktop suite: see coordinator run (`pytest -q tests/`).

## Bridge / allowlist

No change needed. `read_api.py` is already in the Android bridge include list
(`android/app/build.gradle.kts` `include("read_api.py")`); the fix is inside the
already-bridged `reports` operation.

## Out of scope (observation, not changed)

The Summary screen labels credit as "Credit activity" and sums
`direction in {"earned", "used"}`; it does not include `worked` credit. That is
pre-existing, not part of issue #60, and left untouched pending a product
decision. `comp_hours` is computed (comp `used`) but not displayed on the
Summary screen.
