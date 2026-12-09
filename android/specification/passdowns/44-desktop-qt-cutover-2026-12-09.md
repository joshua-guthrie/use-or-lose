# Checkpoint 44 · Desktop Qt cutover — chart/export consolidation (December 9, 2026)

Planner-owned desktop renderer/export surface. Working tree
`issue/16-desktop-qt-cutover` on `6d1a59d` (origin/master). Uncommitted; the
worker reviews and commits. DeepSeek-only (Sol dormant).

This closes milestone-exit checklist item 5 of
`android/implementation/briefs/row-08-8b-8c-admission.md` (recorded open in
`passdowns/43-row-08-hit-region-seam-2026-12-08.md`): the desktop Save/Print
paths for the calendar month report and the leave charts now hand the shared
renderer's bytes to the OS instead of re-encoding through Qt.

## What landed

- `src/useorlose_gui/main_window.py` — the Calendar month report's
  `save_pdf` / `print_month` / `print_preview` no longer build the SVG via
  `render_month_report_svg` and rasterize with `QSvgRenderer` + `QPrinter`.
  `save_pdf` writes `render_calendar_pdf` bytes (US Letter landscape,
  `calendar-usletter`) through `export_file`. `print_month` writes the same
  bytes to a private temp file and hands it to the OS queue via the new
  `_print_file_to_os` helper (`os.startfile(..., "print")` on Windows,
  `lp`/`lpr` elsewhere). `print_preview` loads the shared PDF into a
  `QPdfDocument` and previews that exact page (no SVG, no re-encode of the
  Saved/Printed artifact). The GUI leave charts (`open_leave_chart`,
  `open_yearly_leave_comparison`) now render the shared `balance` /
  `comparison` families through `build_report` + `render_png` (profile
  `balance-1610`) instead of the `run_chart_app` companion subprocess, and
  pass those bytes plus the loaded pixmap to the dialog.
- `src/useorlose_gui/chart_windows.py` — `LeaveChartDialog` accepts the shared
  renderer's PNG bytes and `save_png` writes them verbatim (`write_bytes`); the
  Qt `QPixmap.save` re-encode is gone.
- Tests — `tests/test_gui_print_formatting.py` rewritten to pin the calendar
  PDF bytes against `tests/goldens/renderer/manifest.json` (`calendar-pdf`);
  `tests/test_gui_leave_charts.py` pins the chart PNG bytes (incl. the
  `balance-annual` golden) and the `save_png`-without-bytes warning path;
  `tests/test_export_security.py` updated to the new Save/Print surface while
  keeping every symlink/hardlink ledger-preservation assertion.

## Pinned decisions

- **One renderer.** Desktop calendar Save PDF/Print/Preview and the GUI leave
  chart Save PNG are now byte-identical to the shared renderer (same bytes the
  phone bridge and `use-or-lose calendar-pdf` emit for the same
  fixture/date/profile/version).
- **Calendar `year` = the leave year** (`self.display_ledger_year`, falling
  back to `self.year`). `local_date` = the calendar's `self.today`;
  `first_weekday` follows the First-day-of-week setting (0=Monday, 6=Sunday;
  the calendar PDF grid is always Sunday-start today, so the flag is currently
  inert).
- **Print Preview** previews the shared PDF page via `QPdfDocument` (in-app,
  exact bytes). The actual Print action is `print_month`, which hands the file
  to the OS queue with no Qt rasterization.

## Blocked — needs an owner decision (recorded, not cut over)

1. **Analytics chart Save/Print (`src/useorlose_analytics/charts.py`).** The
   analytics app renders its own Qt/PIL charts (`render_bar_chart`,
   `render_heatmap`, `render_horizontal_bar_chart`, `render_planning_chart`,
   `render_cumulative_usage`) from `analyze_leave_year` data — a separate
   pipeline with no shared-renderer equivalent for several chart types
   (planning, horizontal bars, monthly lifecycle). Cutting it over would mean
   replacing the analytics data+render pipeline, which changes displayed
   content and is a product decision. Left unchanged.
2. **Chart Save PDF and Print (`chart_windows.py`).** The shared renderer
   emits PNG for chart families and has no chart PDF; there is nothing to hand
   to the OS queue for a chart. `save_pdf` / `print_chart` / `_print_document`
   remain the Qt re-encode path until the owner decides (remove the buttons, or
   add a shared-renderer chart-PDF writer).
3. **Calendar boundary month.** `render_calendar_pdf` takes a single `year`
   (leave year) and has no `calendar_year`; for the trailing January of a
   cross-calendar-year leave year, Save/Print renders the leave year's January
   rather than the displayed calendar January. This is the shared renderer's
   existing limitation (same as the CLI); extending `render_calendar_pdf` with
   a `calendar_year` argument is a planner/R3 change outside this surface.

## Evidence

| Check | Result |
| --- | --- |
| `pytest -q tests/test_gui_print_formatting.py tests/test_gui_leave_charts.py tests/test_export_security.py tests/renderer_equivalence.py` | **40 passed.** |
| `pytest -q` (full desktop suite) | **1385 passed, 3 skipped, 8 failed.** The 8 failures are pre-existing environment failures (the installed `/usr/local/bin/use-or-lose` predates the `--require-default-session-v2` session option) in `test_gui_backend.py` / `test_parental_gui.py`, unrelated to this change and reproduced on the untouched tree. |
| `ruff check` + `ruff format --check` on the changed files | clean. |
| `mypy` (as configured: `make check` typecheck) | `Success: no issues found in 4 source files.` |

## Follow-up (stale manual tool, not in this change)

`tools/capture_report_baselines.py::capture_calendar_pdf` still calls the
removed `MainWindow._print_document` (the pre-migration Qt `QPrinter`+
`QSvgRenderer` characterization reference). No test or CI workflow runs that
tool; it is a manual capture script. Its calendar entry is now superseded by
`tests/goldens/renderer/` (the `calendar-pdf` byte golden). The worker should
either retire `capture_calendar_pdf` or repoint it to `render_calendar_pdf`
in a follow-up — out of scope for this change.

## Consumer (worker) notes

- The `useorlose` CLI `calendar-pdf` command and the companion chart apps
  (`annual_leave_chart`, `yearly_leave_comparison_chart.*`, etc.) are
  untouched; `UseOrLoseBackend.run_chart_app` is now unused by the GUI but
  remains a public backend method.
- `_load_store_files` in `main_window.py` mirrors
  `useorlose.commands.calendar_pdf._load_store_files` (config + leave_years +
  holiday_cache) so the GUI snapshot matches the CLI/bridge exactly.
