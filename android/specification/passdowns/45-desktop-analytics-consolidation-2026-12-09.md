# Checkpoint 45 · Desktop Analytics consolidation — shared-renderer charts, chart print, calendar boundary (December 9, 2026)

Planner-owned desktop renderer/export surface. Working tree
`issue/16-desktop-analytics-consolidation` on `b3418b4` (origin/master).
DeepSeek-only (Sol dormant). This closes the three remaining items recorded in
`passdowns/44-desktop-qt-cutover-2026-12-09.md` (owner-approved December 9).

## What landed

- `src/useorlose/render/analytics.py` (new) — pure-stdlib entry points that
  render the desktop Analytics window's view-model data through the *existing*
  shared drawers and `write_png`:
  `render_horizontal_bars_png` (grouped horizontal bars → `draw_horizontal_bars`),
  `render_heatmap_png` (year/month → `draw_heatmap_year` / `draw_heatmap_month`),
  `render_cumulative_png` (→ `draw_cumulative`). Output is byte-reproducible
  and identical to what `render_png` emits for the same family/profile.
- `src/useorlose_analytics/charts.py` — the covered chart renderers
  (`render_horizontal_bar_chart`, `render_heatmap`, `render_monthly_heatmap`,
  `render_cumulative_usage`) now delegate to the shared renderer and load the
  bytes into a QPixmap for display; each has a `..._bytes` sibling so Save PNG
  writes the exact shared bytes. `AnalyticsChartWindow` accepts `png_bytes`,
  `save_png` writes them via `export_file`, `print_chart` hands the shared PNG
  to the OS queue, and `save_pdf`/`_print_document` are removed.
- `src/useorlose_analytics/app.py` + `comparison_view.py` — thread the shared
  PNG bytes from inline rendering into the chart popup so display and save are
  the same bytes.
- `src/useorlose_gui/chart_windows.py` — `LeaveChartDialog` `save_pdf` and
  `_print_document` removed; `print_chart` hands the shared PNG to the OS queue.
- `src/useorlose/exporting.py` — `print_file_to_os` added (shared by the
  calendar `print_month` and both chart dialogs); `render_print_job` is now
  unused but left in place.
- Calendar boundary month — `render_calendar_pdf` and `ReportRequest` gain a
  `calendar_year` argument (leave year vs displayed calendar year). The desktop
  `MainWindow._calendar_pdf_bytes` now passes `calendar_year=self.year`, so a
  leave year's trailing January renders under the next calendar year.

## Pinned decisions

- **One renderer, PNG-only charts.** The shared renderer emits PNG for chart
  families and has no chart-PDF writer. Charts are therefore a PNG surface:
  Save PNG writes the shared bytes; Print hands the shared PNG to the OS queue
  (same as the calendar PDF's `print_month`).
- **Save PDF removed for charts.** Both `LeaveChartDialog` and
  `AnalyticsChartWindow` drop the "Save … as PDF" action. There is no shared
  chart-PDF artifact, and a Qt `QPrinter` re-encode would violate the
  one-renderer rule. **Recorded owner decision needed** if a chart PDF is still
  wanted: the alternative is a shared-renderer chart-PDF writer (a PDF that
  embeds the shared PNG), which is a new product surface, not a cutover.
- **Chart Print = OS queue, no print dialog.** Consistent with the calendar
  `print_month`; no `QPrinter`/`QPrintDialog` rasterization remains in either
  chart dialog.
- **Calendar `calendar_year`** = the displayed calendar year (`self.year`);
  the leave year (`display_ledger_year`) still selects the ledger whose
  balances feed the report. Defaults to the leave year, so the calendar-pdf
  golden and the CLI output are unchanged.

## Charts intentionally not covered (recorded reasons)

- **What-if planner line chart** (`render_planning_chart`) — no shared drawer;
  it is a two-series line chart with a reserve line, event markers, elided and
  word-wrapped caption text and dash styles the integer/stdlib renderer does not
  model. It is display-only: the planner's popup is `ChartPreviewWindow`, which
  has no Save PNG / Save PDF / Print, so it never re-encodes on export.
- **Vertical grouped-bar chart** (`render_bar_chart`) — no shared drawer and
  unused by the application (exercised only by `test_analytics_gui.py`). Left
  on Qt.

## Versions

- `RENDERER_VERSION` and `ATLAS_VERSION` unchanged. The new analytics entry
  points reuse existing drawers and change no existing family's bytes; the
  `calendar_year` argument is additive (defaults to the leave year). The
  `tests/goldens/renderer/manifest.json` bytes are unchanged (calendar-pdf
  golden re-verified).

## Evidence

| Check | Result |
| --- | --- |
| `pytest -q` (full desktop suite) | **1379 passed, 3 skipped, 8 failed.** The 8 failures are the pre-existing environment failures from checkpoint 44 (`test_gui_backend.py::test_selected_store_write_identity_binds_creates_and_guards`, `test_gui_backend.py::test_export_identity_outside_inside_and_stale`, and 6 in `test_parental_gui.py`): the installed `/usr/local/bin/use-or-lose` predates the `--require-default-session-v2` session option. None are in files touched here; they reproduce on the untouched tree. |
| `ruff check` + `ruff format --check` on `src/` and the touched tests | clean |
| `mypy` (as configured) | unchanged from baseline: 247 pre-existing errors in 18 transitively-imported files; none in the 4 configured target files; no new errors from this change. |

## Consumer notes

- `useorlose.exporting.render_print_job` is now unused (the last QPrinter
  print-to-file callers were removed). It is left in place; a follow-up may
  retire it.
- `tools/capture_report_baselines.py::capture_calendar_pdf` still calls the
  removed `MainWindow._print_document` (stale since PR #53; see checkpoint 44).
  Unchanged here and still not run by any CI/test.
- The CLI `use-or-lose calendar-pdf` command does not yet expose
  `--calendar-year` (the `month` command does). The renderer supports it; a
  follow-up can add the CLI option if the boundary month matters there.
