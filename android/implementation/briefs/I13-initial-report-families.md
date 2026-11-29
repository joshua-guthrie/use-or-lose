# I13 · Initial report families

**Draft.** I13 delivers the Reports tab's first families: the summary, the seasonality and heatmap inputs, and the shared expanded route. Bound to the tree at `f8e4fb6` (I12 complete).

## What lands

1. **A `reports` read on the shared facade** — the per-year summary (physical usage, overtime/comp/credit activity, warnings), the month/weekday/pay-period series and the category totals, computed from the ledger by the pure core (the desktop analytics stay the reference for the same numbers).
2. **The Reports tab** — the year's summary and the Seasonality/Cumulative entry points, with the shared expanded route (orientation and source-row link) handed to I14.
3. **The heatmap** — the calendar-heatmap inputs (per-day activity) rendered on the phone.

## Decisions

- **D-REP-1 · One `reports` operation.** The facade returns the summary + series + heatmap inputs in one read; the phone renders from it. The desktop analytics keep their own module; the acceptance numbers are the parity gate.
- **D-REP-2 · The Reports tab entry.** The bottom tab opens the summary for the displayed year; Seasonality and Heatmap open as sub-screens; the expanded source-row route is shared.
- **D-REP-3 · The fixture.** The Reports fixture (analytics-history) pins the expected numbers; built by the fixture builder.

## Verification

- Desktop: the full suite green; the summary numbers verified against the desktop analytics on the Reports fixture.
- Android: `T-REP-SUM-01`, `T-REP-SEA-01`, `T-REP-HEAT-01`, `T-REP-EXPAND-01` on device; the visual loop against the reports boards.

Reply "approve" (or adjust) and I'll implement in the usual phases.
