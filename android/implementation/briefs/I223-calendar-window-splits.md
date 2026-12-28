# I223 · Extract Calendar print/export and report-panel helpers

[#223](https://github.com/joshua-guthrie/use-or-lose/issues/223) ·
M-13/OOP-002 / roadmap 21b. **R1** for two desktop presentation
extractions with explicit existing interfaces. Do not change safeguards,
store selection, rendering policy or leave calculations. Base and
governing revision: `origin/release/1.4.1` at
`e84e8dc31b5a51e67520ee0498a13f44942c2e22`, after #214. Target
`release/1.4.1`. No new owner decision.

### Exact write allowlist

- `src/useorlose_gui/main_window.py`
- `src/useorlose_gui/calendar_print_export.py` (new)
- `src/useorlose_gui/calendar_report_panels.py` (new)
- `tests/test_calendar_window_splits.py` (new)
- `android/qa/reports/I223.md`, `android/implementation/passdowns/I223.md`
  (evidence outside the tested source snapshot)

Independent reviewer owns `android/reviews/code/I223.md`. All other
paths read-only, especially `useorlose_gui/settings.py` (#237),
`backend.py`, `useorlose/exporting.py`, shared renderer and calculations,
fixtures/goldens, import/restore, packaging, Android app code, READMEs,
root passdown, resources, CI and Gradle.

### Increment A · Print/export only

Move the action implementation into functions in
`calendar_print_export.py`: `calendar_pdf_bytes`, `print_preview`,
`print_month`, `save_pdf`, `export_backup`. `MainWindow` keeps the
existing action methods (`_calendar_pdf_bytes`, `print_preview`,
`print_month`, `save_pdf`, `export_data`) as thin adapters. Keep the
same parents for Qt dialogs; pass bound callbacks and needed values,
not a helper that imports `MainWindow` or probes the window's internals.
In particular:

- `_calendar_pdf_bytes` passes the existing `_snapshot_files` callback,
  display/ledger year, month, frozen-or-current local date and
  first-weekday value. Keep the exact `render_calendar_pdf` call,
  including the distinction between `year` and `calendar_year`.
  Don't move `_snapshot_files`, selection, or session checks.
- Preserve ordering of dialog / render / filesystem operations and the
  existing try/except boundaries. Keep the PDF printer adapter
  `main_window._print_file_to_os` callable and pass it into the extracted
  print helper (existing tests intercept it). Use the window's existing
  `_calendar_pdf_bytes` callback so tests and errors still exercise the
  same seam. Keep preview page scaling, parenting and temp cleanup;
  OS printing receives the exact generated PDF, not preview raster
  data. Don't redesign error handling.
- `MainWindow.save_pdf` must not resolve the selected store sooner than
  before: pass a callable to resolve its protected data dir at the
  existing point, after file selection and render. Keep
  `export_file(path, data_dir)` and temporary staging semantics. Backups
  keep `external_export_destination` then the same
  `backend.run_text(["export-data", "--output", path], readonly=True)`;
  pass the backend/callbacks, not new storage access. Keep dialog
  titles, filters, initial paths and messages. Do not move write or
  import workflows or add a new save/external path.

Commit and test increment A before moving panel code. Use the first
comparison below plus `test_gui_print_formatting.py`,
`test_export_security.py`, and `test_desktop_snapshot_reader.py`
(pending journal refusal through Save PDF).

### Increment B · Report-panel presentation only

Move the content preparation from `MainWindow._render_pay_periods` and
`_render_balances` to `calendar_report_panels.py`: `pay_period_panel_content`
returns ordered period title/Pay date/headers/rows and footer or empty
text; `balance_panel_content` returns status/tooltip text and ordered
balance row cells. Use explicit payload inputs and the existing label
and formatting rules. Move the purely presentational `_pay_period_rows`,
`_fmt_signed`, `_exact_hours` and `_PAY_PERIOD_USED_NOTE` with the first
helper; retain the `main_window._pay_period_rows(period)` compatibility
import/adapter (existing tests import it). Prefer shared formatting
inputs or callbacks from the window for `_fmt`, `_nonzero`, category
labels and formatted balance date; do not import back from the window or
copy the formatting rules. Keep pay-date offset, carryover and snapshot
refresh outside the helpers.

Leave Qt widget construction, layout, focus, `QTimer` sizing callbacks,
resize/refit behavior and parent ownership in `MainWindow`. Preserve
status bar and balance tooltip parity, the date fallback, unknown and
zero balance handling, minimum header widths and alignment. Move
existing I214 presentation rules verbatim: exact-decimal Other,
loss-only rows, legacy totals fallback and conditional Other header.
No formula changes, no renderer merge, no new class hierarchy.
Commit B separately and re-run A plus B on the final candidate.

### Backward-compatibility risk assessment

Visible menus, report cells, labels, printing and file bytes are
compatibility surfaces, as are guarded export and blocked-store
messages. No new format or destination policy. Use whole-widget
projections/byte captures rather than treating unit tests as proof that
the menu still reaches the right action. Avoid physical printing.

### Fixtures and whole-result comparison

Use `android/qa/fixtures/calendar-2026/` (adjacent manifest tree SHA-256
`03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9`),
fixed clock `2026-01-16` America/New_York. Inputs `config.json`,
`leave_years/2026.json` and `holiday_cache/federal_holidays_2026.json`
are pinned individually in the manifest. Standard January PDF oracle:
`tests/goldens/renderer/manifest.json`, entry `calendar-pdf`, size
16,742, SHA-256
`6046b9053e2a5b802023f79c0d55cf3c2bd1411a46a96fb4d282b2e50065ce77`.
Use the same store for January 2027 with `display_ledger_year=2026`,
`year=2027`, and `today=2027-01-05`; PDF title must be January 2027.
No committed golden changes.

Implement two characterization tests **against the old `MainWindow`
entry points first**, so they run against both source trees. They
assert meaningful behavior normally, and write the following complete
captures when `I223_CAPTURE` is set:

- `test_i223_print_export_capture`: exercise the actual menu actions by
  triggering their `QAction`s (`File` Print Preview, Print Month and
  Save Month as PDF; `Tools` Export Use or Lose Data). Record menus and
  action order, file-dialog arguments, titles/messages and which action
  reached each stub. Send print output to an intercepted
  `_print_file_to_os`, and intercept the preview modal runner (no
  printer); record loaded page count and page size and verify cleanup
  after success/refusal. Save and capture raw `january.pdf`,
  `january-2027.pdf` and `printed.pdf`; standard Save and print must be
  byte-identical. For `backup.json` intercept the backend transport with
  a local `CliRunner` invocation of the real `useorlose.cli.app` and
  freeze `useorlose.commands.data._datetime.now()` at
  `2026-01-16T12:00:00`. Assert the precise arguments, `readonly=True`,
  one successful export, and raw archive byte equality across trees.
  Set `I223_STORE` to the **same absolute path** in both passes (the
  archive stores `source_label`). Stub dialog cancellation and ensure
  no render/write, test a failed render/print and guarded destination,
  and assert warning title/text, intact destination and no temp leak.
  Normalize only scratch paths in the captured dialog trace JSON, not
  any bytes in the artifacts.
- `test_i223_report_panels_capture`: load the frozen fixture using
  `read_api.month_view(files, {"year": 2026, "month": 1}, local_date=...)`
  and `read_api.dated_balance(files, {"year": 2026, "as_of":
  "2026-01-16"}, local_date=...)`, assigning the results to the
  window's existing inputs. Call `_render_pay_periods` and
  `_render_balances`. Capture all group titles and Pay date labels,
  footer or empty message, each table's headings and all cell text
  and alignments, plus status message and tooltip in `panels.json`.
  Include an empty/no-touching-period case, and an Other case by
  replacing one in-memory period's `movements` with
  `{"comp": {"forfeited": 1.005}}`; assert loss-only visibility and
  `-1.01`. Check a second render removes stale rows. Compare logical
  output rather than pixel dimensions across platforms; retain existing
  width tests and focus/resize behavior. No change to real records.

When `I223_STORE` is absent make a temporary copy. Store use is
read-only; compare path/hash/mtime manifests before and after. Put
preview staging under scratch. For the cross-tree captures use the
same working directory, locale/style and toolchain, and stable output
filenames (not OS temp names). The worker can run:

```bash
# Repository root, with the candidate's editable .[dev] environment.
set -eu
export QT_QPA_PLATFORM=offscreen LC_ALL=C TZ=America/New_York
root="$PWD"
tmp=$(mktemp -d /tmp/opencode/i223-oracle.XXXXXX)
mkdir "$tmp/base" "$tmp/before" "$tmp/after"
git archive e84e8dc31b5a51e67520ee0498a13f44942c2e22 src | tar -x -C "$tmp/base"
cp -R android/qa/fixtures/calendar-2026 "$tmp/store"
export I223_STORE="$tmp/store"
# At checkpoint A set selector=test_i223_print_export_capture; at B run both.
selector='test_i223_print_export_capture or test_i223_report_panels_capture'
I223_CAPTURE="$tmp/before" PYTHONPATH="$tmp/base/src" \
  python -m pytest -q tests/test_calendar_window_splits.py -k "$selector"
I223_CAPTURE="$tmp/after" PYTHONPATH="$root/src" \
  python -m pytest -q tests/test_calendar_window_splits.py -k "$selector"
diff -ru "$tmp/before" "$tmp/after"
sha256sum "$tmp"/after/*.pdf "$tmp"/after/backup.json
python -m pytest -q tests/test_calendar_window_splits.py \
  tests/test_gui_print_formatting.py tests/test_export_security.py \
  tests/test_desktop_snapshot_reader.py tests/test_gui_tools_menu.py \
  tests/test_gui_pay_periods.py tests/test_pay_period_other_display.py \
  tests/test_gui_balance_table.py tests/test_qt_column_sanity.py \
  tests/test_hour_display_rounding.py tests/test_gui_preferences_and_balances.py
make check
```

Expected: `diff` silent; all tests pass, standard PDF hashes match the
oracle, PDF and backup outputs match byte-for-byte, and the blocked or
cancelled actions do not touch the store. At the base the planner
verified the existing PDF, export security, Tools menu, pay-period and
balance-table tests on Linux/Python 3.13.7. The new capture pair must
be run on the old code as well as the candidate. Run the desktop checks on
Linux and Windows CI; no device check required. Record both increment
SHAs, full-candidate QA and independent verdict per
[07.02](../../specification/chapters/07-organization/07-02-multi-model-development-workflow.md).
