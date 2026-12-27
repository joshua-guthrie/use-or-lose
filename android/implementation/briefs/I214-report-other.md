# I214 · Show Other only when a report has something to show

## Assignment

Planner design pin, 2026-12-26, against `origin/release/1.4.1` at
`80cd238458bf2a9293be9c0f49d10eda37fb5a01`. [Owner direction](https://github.com/joshua-guthrie/use-or-lose/pull/212)
tracked by [#214](https://github.com/joshua-guthrie/use-or-lose/issues/214).
R1: display projections only; any change to movement semantics is R3 and out
of bounds. ACCT-006 [QA](../../qa/reports/I181.md) and D4 [QA](../../qa/reports/I183.md)
are prerequisites. Coordinator pins this commit in the packet and records
admission against the [handoff gate](../../specification/chapters/07-organization/07-03-design-and-implementation-handoffs.md).

Read `src/useorlose/ledger.py` (`MOVEMENT_KINDS`, `_movements_for_range`),
`src/useorlose/report_data.py` (`_pay_period_report_result`), then edit only:

- `src/useorlose/render/layouts/pay_period.py` (`_subcolumn_values`, `sheet_width`,
  `draw_pay_period`, `build_pay_period_pdf`) and `src/useorlose/render/__init__.py`
  (`_dimensions` pay-period branch): the shared pay-period sheet family,
  including standard PNG, high-resolution PNG and vector PDF, regardless of
  caller. Share the visibility/geometry projection between PNG and PDF.
- `src/useorlose_gui/main_window.py` (`MainWindow._render_pay_periods`,
  `_pay_period_rows`, `_PAY_PERIOD_USED_NOTE`): desktop Calendar month sidebar
  pay-period tables.
- `src/useorlose_analytics/app.py` (`NET_COLUMNS`, `SEASONALITY_VIEWS`,
  `_render_seasonality`): desktop Analytics → Seasonality → Net Leave
  Accumulation by Month, including its Open Chart table and chart exports.
- Focused tests and the approved renderer manifest rows below. No changes to
  inputs, ledgers, balances, JSON, report eligibility, filter or drilldown IDs,
  phone period cards, Calendar/month PDF or PNG, CLI text, or other analytics
  views (including the absence-only Leave Used reports).

## Behavior and contracts

All values are hours. Present Other as a **signed change**: increases positive,
reductions negative. Never use a balance difference to infer a movement.

| Surface | Columns in order | Used | Other |
| --- | --- | --- | --- |
| Export sheet, per bank | Earned, Used, Other, Bal | Keep existing `used + expired + forfeited + paid_out` | `adjustment - availability_only`; don't move those three loss buckets out of Used on this surface |
| Desktop month sidebar | Leave Category, Earned, Used, Other, Balance | With movement data: only `used` (including any existing FMLA tracking rows) | `adjustment - expired - forfeited - paid_out - availability_only`; includes generated or recorded loss, canonical credit-cap reduction through `adjustment`, and PPL expiry from the distinct-event PPL aggregate; don't sum windows. Warn-only availability is not a loss of ledger hours. |
| Desktop Analytics net view | Month, Earned or Added, Used, Other, Net Change | Keep existing physical absence | `-expired - forfeited - paid_out` from the existing `net_accumulation` rows (replace those three columns and chart series, preserve existing net). Do not count an adjustment already in Earned or Added again, or invent an availability-only movement in this older ledger-only view. Disclose in the view that Other here covers the expired, forfeited and paid-out hours in the report's inputs. |

No ordinary earned/restored credits, physical use, FMLA tracking, overtime
worked, opening/carry-over, balances, projected year-end excess **not yet a
movement**, or duplicated transaction detail goes into Other. For legacy
sidebar inputs without a movement breakdown keep the legacy Used fallback,
with no Other inferred. When a breakdown is present, a missing category has
zero movement; do not fall back to legacy gross Used for that category. Preserve
unknown balances as unknown. Replace the sidebar footer with: “Used shows leave
you took or tracked. Other shows adjustments and hours that expired, were
forfeited, were paid out, or became unavailable. Those losses do not count
toward FMLA.” Export footer keeps the Used explanation and explains Other as
adjustments and changes in availability; neither footer should suggest Other
is an absence or a new balance calculation.

Compute each cell from unrounded inputs before D4 (`format_hours_compact`,
nearest hundredth, ties away from zero, no negative zero). Use original total
buckets for export Totals; do not sum text or rounded period values. Hide the
whole Other column when **all displayed Other cells round to zero**: one
shared decision across all visible export banks, periods and Totals; one per
sidebar period table across its rows; one across visible months in the net
view, shared by chart, table and Open Chart. Not per row and not an annual-net
predicate: two nonzero rows cancelling in Totals still display the column.
Carry-over Other is always blank. An otherwise-empty sidebar category row
with nonzero Other must remain visible. Preserve existing empty/no-data flow.

## Screen and resource checklist

Remove the space, not just the label, when Other is hidden. Preserve the
sheet's carry-over row, category blocks, date labels, footer, and tap bounds;
recompute widths and highlight/align the rightmost Balance in either layout.
Retain the existing normal/4× scale and no-clipping behavior for the widest
bank set. On Qt check narrow and wide sidebar fitting, sorting and drilldown
unchanged in Analytics, and matching columns in Open Chart.

## Verification

- From root: `QT_QPA_PLATFORM=offscreen make PYTHON=/home/jlguthri/bin/fedleave/.venv/bin/python check` → exit 0. Focus `tests/test_accounting_movement_parity.py`, `tests/test_gui_pay_periods.py`, `tests/test_analytics_gui.py`, `tests/test_renderer_hit_regions.py` and add a layout regression in `tests/test_pay_period_other_display.py`.
- Use `android/qa/fixtures/calendar-2026` (tree digest
  `03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9`,
  `calendar-2026.manifest.json`), frozen `2026-01-16`, for existing goldens.
  In a disposable checkout run `python tools/capture_report_results.py`,
  `python tools/capture_renderer_goldens.py`, `python tools/capture_renderer_hit_regions.py`
  with the same venv. Typed results stay byte-identical; review only the
  pay_period/pay_period-hi/pay_period-pdf renderer deltas and any corresponding
  hit bounds. All other families stay byte-identical.
- Cover clean sheet/table (only earned/used); separately, existing E08
  travel-comp fixture from `tests/test_accounting_movement_parity.py` (8 h
  forfeited on 2026-02-07 is desktop sidebar Other −8 and Used 0; export
  Used 8 and no Other from forfeiture alone). For Analytics use synthetic
  `net_accumulation` rows with an expired 8 h and a zero-loss row (Other −8,
  then zero; Net Change unchanged), then reload with only a zero row and
  confirm Other leaves the table and chart. Verify a PPL expiry via the
  existing E06 parity fixture, with no new FMLA usage. Cover adjusted-only,
  warn-only, combined +2.125 adjustment and 8 unavailable (export Other
  −5.88), sub-cent only, 1.125 + 1.125 + 0.004 → 2.25, signed cancellation
  across rows (don't hide), and totals alone rounding to nonzero (don't hide).
  Check storage hashes before and after repeat reads.
- Post fresh light-mode synthetic captures **in #214**: standard export PNG
  with no Other; standard export PNG with warn-only Other; matching vector
  PDF page with Other; Qt Calendar sidebar with Other absent and present
  (expiry/forfeiture); Qt Analytics net view with Other absent and present
  (expiry, chart + table). Include year/period or month, fixture and inputs in
  each caption. Inspect 4× output at native scale and retain crop/log evidence
  in QA. Use the project image agent for visual comparison.

## Handoff

Implementation → `android/qa/reports/I214.md` → independent candidate-bound
`android/reviews/code/I214.md` → `android/implementation/passdowns/I214.md`.
Issue stays open until owner sees fresh captures, QA passes, and review and
integration are recorded on the release line. No README fact changes.
