# I252 · Calendar Print Preview on native Windows

**Dispatch:** #252, R1 (isolated Qt preview adapter), base `930ebf973afa0cf5378c55ee73ed22863a920fb5`, target `release/1.4.1`. #253 supplied the extracted adapter. No product decision is outstanding.

**Write allowlist (main repo):**

- `src/useorlose_gui/calendar_print_export.py`
- `tests/test_calendar_window_splits.py`
- `android/implementation/briefs/I252-print-preview-fix.md` (carry this brief unchanged)
- `android/qa/reports/I252.md`, `android/implementation/passdowns/I252.md`, `android/reviews/code/I252.md` (independent reviewer owns the last file)

## Design

`MainWindow`'s File → Print Preview action already calls `calendar_print_export.print_preview`. That function passes a temporary filename to `QPdfDocument.load`, then unlinks it while the document can still read it. Windows refuses the unlink. Move the in-memory device into production: open a `QBuffer` read-only over the PDF bytes, call the real `QPdfDocument.load(QIODevice)` overload (it returns no error enum), and require `Status.Ready` and a positive page count before opening the dialog. Keep the document and open device alive through `preview.exec()` and all page paints; close the document before closing the device in `finally`, including rejected input and early exits. With already complete in-memory data, test that `Ready` is reached with the pinned Qt; if not, stop and report rather than spin or show an empty preview. Do not stage a preview PDF on disk. Keep the existing warning text for rejected PDF data, render-error handling, parent, fit/centering and first-page behavior. Do not change `calendar_pdf_bytes`, `print_month`, `save_pdf`, `export_backup`, the printer adapter, or leave-data code.

## Verification and acceptance

Use the test-owned copy of `android/qa/fixtures/calendar-2026/` from `tests/test_calendar_window_splits.py` (`calendar-2026.manifest.json` SHA-256 `03e6c7066ed01de33ad4717d3b84b858cce4803ee683af5b98dae1036bb682cf`; tree `03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9`), local date `2026-01-16`. The I223 scenario's January print/save expected SHA-256 is `6046b9053e2a5b802023f79c0d55cf3c2bd1411a46a96fb4d282b2e50065ce77`, 16,742 bytes. Do not refresh that expectation.

- Remove I223's `recording_load` substitution and `load_fail` fake; a test must not redirect a filename load to a buffer. In `test_i223_print_export_capture`, use real PDF input, use malformed PDF bytes only for refusal, and observe the actual Qt document. A temporary directory is fine for print/save assertions; verify preview allocates no temp file (including transient staging) without touching the real Qt loader.
- Add `test_i252_print_preview_native_path` in the same file, runnable on Linux and Windows. Drive the real File action with the fixture and real renderer. Enter the real preview modal with bounded timer-driven observation and dismissal (always close it even when observations fail); capture that the real document has one 792 × 612 point page and renders a non-null image with non-white content while the modal is open. Prove the preview actually shows and paints, can close and reopen, does not reach `_print_file_to_os`, and has no scratch PDF during/after preview. Do not patch `QPdfDocument.load`, `render`, the platform, or production buffer lifetime. A warning capture and a spy/failing sentinel for preview-only file staging are allowed. Show that the base's native Windows path fails the success check and that the candidate passes; quarantine any GUI artifact to synthetic data.
- On invalid PDF bytes the actual loader refuses, no modal opens, one existing warning is reported, and no temp PDF remains. A renderer exception still warns. Existing I223 assertions preserve exact print/save bytes, trailing January selection, save cancellation and destination guard, backup command/contents, and datastore paths, digests and mtimes.
- Linux: `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_calendar_window_splits.py tests/test_gui_print_formatting.py`. Native Windows PowerShell: `$env:QT_QPA_PLATFORM='offscreen'; python -m pytest -q tests/test_calendar_window_splits.py tests/test_gui_print_formatting.py`. Expect all selected tests to pass without skipping the new case. Coordinator links the Windows 3.13 CI push result (`tests (windows-latest)` in `.github/workflows/ci.yml`); no Wine or Linux-only pass counts. Rehearse the real Calendar UI on Windows with a synthetic month, then close the preview without printing. Record Qt version, test IDs, candidate and logs; if packaged verification is unavailable, mark that gate pending rather than claiming it ran.

**Backward compatibility:** No settings, renderer bytes, data or CLI contract change. Preview now holds PDF bytes in memory for the dialog's lifetime instead of using a disk file. Preserve the existing print and backup gates above. Separate candidate-bound QA and independent verdict are required before integration.
