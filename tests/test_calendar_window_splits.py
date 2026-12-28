"""Characterization captures for the I223 calendar window splits, plus the
I252 print-preview native-path regression test.

Two tests exercise the *old* ``MainWindow`` entry points (the action
methods and the report renderers) so this same file runs unchanged
against the pre-split tree and the candidate.  Normally they assert
meaningful behavior; with ``I223_CAPTURE`` set they additionally write
complete, deterministic captures (menus, dialog traces, PDF/backup
artifacts, panel text) for a cross-tree ``diff``.

Since I252, the preview scenarios also assert that Print Preview stages
no temporary PDF: the pre-fix base tree fails those checks (on native
Windows it fails before the preview opens, with the open-file unlink
error that issue is about).  ``test_i252_print_preview_native_path``
drives the real preview modal on the real in-memory document path.

The store is read-only: with ``I223_STORE`` set the same absolute path
serves both passes (the backup archive embeds ``source_data_dir``);
otherwise a temporary copy is made.  Only scratch/store/capture path
prefixes are normalized in the dialog trace, never artifact bytes.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from datetime import date, datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QByteArray, QEventLoop, QIODevice, QObject, QTimer
from PySide6.QtGui import QImage
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPrintSupport import QPrinter, QPrintPreviewDialog
from PySide6.QtWidgets import QApplication, QFileDialog, QGroupBox, QLabel, QMessageBox, QWidget
from typer.testing import CliRunner

from useorlose.cli import app
from useorlose.config import get_default_data_dir
from useorlose.read_api import dated_balance, month_view
from useorlose_gui.main_window import _PAY_PERIOD_USED_NOTE, MainWindow
from useorlose_gui.settings import GuiSettings

REPO = Path(__file__).resolve().parents[1]
CALENDAR_FIXTURE = REPO / "android" / "qa" / "fixtures" / "calendar-2026"
FROZEN_DAY = "2026-01-16"
EMPTY_PERIODS_TEXT = "No pay periods touch this month."
GOLDEN_CALENDAR_PDF_SHA = "6046b9053e2a5b802023f79c0d55cf3c2bd1411a46a96fb4d282b2e50065ce77"
GOLDEN_CALENDAR_PDF_SIZE = 16_742
PREVIEW_POLL_MS = 50
PREVIEW_MAX_ATTEMPTS = 60  # about 3 s of bounded waiting before the observer gives up and escapes


def _application() -> QApplication:
    return QApplication.instance() or QApplication([])


def _store_from_env_or(tmp_path: Path) -> Path:
    value = os.environ.get("I223_STORE")
    if value:
        return Path(value)
    store = tmp_path / "store"
    shutil.copytree(CALENDAR_FIXTURE, store)
    return store


def _capture_dir(tmp_path: Path) -> Path:
    value = os.environ.get("I223_CAPTURE")
    return Path(value) if value else tmp_path / "capture"


def _fixture_files(store: Path) -> dict[str, object]:
    return {
        "config.json": json.loads((store / "config.json").read_text(encoding="utf-8")),
        "leave_years/2026.json": json.loads((store / "leave_years" / "2026.json").read_text(encoding="utf-8")),
        "holiday_cache/federal_holidays_2026.json": json.loads(
            (store / "holiday_cache" / "federal_holidays_2026.json").read_text(encoding="utf-8")
        ),
    }


def _store_manifest(store: Path) -> dict[str, tuple[str, int]]:
    manifest: dict[str, tuple[str, int]] = {}
    for path in sorted(store.rglob("*")):
        if path.is_file():
            stat = path.stat()
            manifest[str(path.relative_to(store))] = (hashlib.sha256(path.read_bytes()).hexdigest(), stat.st_mtime_ns)
    return manifest


def _normalize_trace(node: object, prefixes: list[tuple[str, str]]) -> object:
    """Replace path prefixes in strings; leave every other value intact."""
    if isinstance(node, str):
        for prefix, placeholder in prefixes:
            if node.startswith(prefix):
                return placeholder + node[len(prefix) :]
        return node
    if isinstance(node, list):
        return [_normalize_trace(item, prefixes) for item in node]
    if isinstance(node, dict):
        return {key: _normalize_trace(value, prefixes) for key, value in node.items()}
    return node


def _flush_events() -> None:
    """Run one event-loop turn so deleteLater() and singleShot(0) land."""
    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    QTimer.singleShot(0, loop.quit)
    loop.exec()


class _UnexpectedModalGuard(QObject):
    """Close and record any modal that opens during a bounded observation.

    The negative-path triggers (renderer error, malformed input) are
    synchronous and must open no modal.  If a regression opens one, the
    modal's event loop runs and this guard closes it on the next poll, so
    the trigger returns and the test fails on the recorded observation
    instead of hanging.  When no modal ever appears, the polls are bounded
    and ``stop()`` simply cancels the pending timer; if the bound expires
    while an event loop is still running, the guard records the miss and
    closes all windows as a hard stop.
    """

    def __init__(self, *, poll_ms: int = PREVIEW_POLL_MS, max_attempts: int = PREVIEW_MAX_ATTEMPTS) -> None:
        super().__init__()
        self.poll_ms = poll_ms
        self.max_attempts = max_attempts
        self.observed: list[dict] = []
        self.attempts = 0
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._tick)

    def begin(self) -> None:
        self.attempts = 0
        self.timer.start(self.poll_ms)

    def stop(self) -> None:
        self.timer.stop()

    def _tick(self) -> None:
        self.attempts += 1
        modal = QApplication.activeModalWidget()
        if modal is None:
            if self.attempts < self.max_attempts:
                self.timer.start()
                return
            self.observed.append({"event": "no-modal-within-bound", "attempts": self.attempts})
            QApplication.closeAllWindows()  # hard stop so the test cannot hang
            return
        try:
            self.observed.append(
                {"event": "unexpected-modal", "dialog": type(modal).__name__, "attempts": self.attempts}
            )
        finally:
            modal.close()


def _trigger(window: MainWindow, menu_title: str, action_text: str) -> None:
    # Plain loops, not generator expressions: PySide6 6.11.1 (the shared
    # host venv) deletes the C++ QMenu behind a wrapper that a generator
    # expression hands back from ``QAction.menu()``; 6.11.3 (CI) does not.
    menu = None
    for action in window.menuBar().actions():
        if action.text() == menu_title:
            menu = action.menu()
            break
    assert menu is not None, f"menu {menu_title!r} not found"
    found = None
    for action in menu.actions():
        if action.text() == action_text:
            found = action
            break
    assert found is not None, f"action {action_text!r} not found in menu {menu_title!r}"
    found.trigger()


def _capture_pay_period_panels(window: MainWindow) -> dict:
    panels: dict = {"group_titles": [], "pay_date_labels": [], "footer": None, "empty_message": None, "tables": []}
    for group in window.pay_period_widget.findChildren(QGroupBox):
        panels["group_titles"].append(group.title())
    for label in window.pay_period_widget.findChildren(QLabel):
        if label.text() == _PAY_PERIOD_USED_NOTE:
            panels["footer"] = label.text()
        elif label.text() == EMPTY_PERIODS_TEXT:
            panels["empty_message"] = label.text()
        elif label.text().startswith("Pay date:"):
            panels["pay_date_labels"].append(label.text())
    for table in window.pay_period_tables:
        panels["tables"].append(
            {
                "headers": [table.horizontalHeaderItem(column).text() for column in range(table.columnCount())],
                "header_alignments": [
                    int(table.horizontalHeaderItem(column).textAlignment()) for column in range(table.columnCount())
                ],
                "rows": [
                    [
                        {
                            "text": table.item(row, column).text() if table.item(row, column) is not None else None,
                            "alignment": int(table.item(row, column).textAlignment())
                            if table.item(row, column) is not None
                            else None,
                        }
                        for column in range(table.columnCount())
                    ]
                    for row in range(table.rowCount())
                ],
            }
        )
    return panels


def _capture_balance_panel(window: MainWindow) -> dict:
    table = window.balance_table
    return {
        "status_message": window.statusBar().currentMessage(),
        "tooltip": window.balance_button.toolTip(),
        "headers": [table.horizontalHeaderItem(column).text() for column in range(table.columnCount())],
        "row_count": table.rowCount(),
        "rows": [
            [
                {
                    "text": table.item(row, column).text() if table.item(row, column) is not None else None,
                    "alignment": int(table.item(row, column).textAlignment())
                    if table.item(row, column) is not None
                    else None,
                }
                for column in range(table.columnCount())
            ]
            for row in range(table.rowCount())
        ],
    }


class _FrozenExportClock(datetime):
    """A ``datetime`` whose ``now()`` is pinned for deterministic archives."""

    @classmethod
    def now(cls, tz=None):
        return cls(2026, 1, 16, 12, 0, 0)


class _RecordingBackend:
    """The window's backend transport run through the real local CLI."""

    def __init__(self, store: Path):
        self.store = store
        self.calls: list[tuple[list[str], bool]] = []

    def data_directory(self) -> Path:
        return self.store

    def run_text(self, args, *, include_data_dir: bool = True, readonly: bool = False) -> str:
        self.calls.append((list(args), readonly))
        result = CliRunner().invoke(app, [*args, "--data-dir", str(self.store)])
        if result.exit_code != 0:
            from useorlose_gui.backend import BackendError

            raise BackendError((result.stderr or result.stdout or "useorlose command failed").strip())
        return result.stdout


def test_i223_print_export_capture(monkeypatch, tmp_path):
    """The File/Tools print, save and export actions through the old seams."""
    _application()
    store = _store_from_env_or(tmp_path)
    # The supplied store is measured before ANY setup could write to it, and
    # the test never writes to it: the guarded-destination scenario runs
    # against a separate test-owned copy (I223-01).
    before_manifest = _store_manifest(store)
    pre_existing_marker = (store / "evil.pdf").read_bytes() if (store / "evil.pdf").exists() else None
    capture = _capture_dir(tmp_path)
    capture.mkdir(parents=True, exist_ok=True)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    guarded_store = tmp_path / "guarded"
    shutil.copytree(CALENDAR_FIXTURE, guarded_store)
    marker = guarded_store / "existing.pdf"
    marker.write_bytes(b"marker")
    guarded_before = _store_manifest(guarded_store)

    events: list[dict] = []
    warnings: list[tuple[str, str]] = []
    infos: list[tuple[str, str]] = []
    printed: list[bytes] = []
    save_returns = [
        str(capture / "january.pdf"),
        str(capture / "january-2027.pdf"),
        "",  # cancelled save: no render, no write
        str(marker),  # guarded destination inside a test-owned store copy
        str(capture / "backup.json"),
        "",  # cancelled export
    ]

    def fake_save(parent, title, default, filter_):
        selected = save_returns.pop(0)
        events.append(
            {
                "event": "save-file-dialog",
                "title": title,
                "default": default,
                "filter": filter_,
                "selected": selected,
            }
        )
        return selected, filter_

    def fake_warning(parent, title, message):
        warnings.append((title, message))
        events.append({"event": "warning", "title": title, "message": message})

    def fake_information(parent, title, message):
        infos.append((title, message))
        events.append({"event": "information", "title": title, "message": message})

    def fake_print(path):
        payload = Path(path).read_bytes()
        printed.append(payload)
        events.append({"event": "os-print", "bytes_sha256": hashlib.sha256(payload).hexdigest()})

    import useorlose_gui.main_window as gui_module

    monkeypatch.setattr(QFileDialog, "getSaveFileName", fake_save)
    monkeypatch.setattr(QMessageBox, "warning", fake_warning)
    monkeypatch.setattr(QMessageBox, "information", fake_information)
    monkeypatch.setattr(gui_module, "_print_file_to_os", fake_print)
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))

    previews: list[QPrintPreviewDialog] = []
    staged_calls: list[tuple[str, ...]] = []
    real_named_temp = tempfile.NamedTemporaryFile

    def spying_named_temp(*args, **kwargs):
        staged_calls.append((kwargs.get("suffix"), kwargs.get("delete")))
        return real_named_temp(*args, **kwargs)

    monkeypatch.setattr(tempfile, "NamedTemporaryFile", spying_named_temp)

    def fake_exec(self):
        previews.append(self)
        # The real document (no load redirection): print_preview keeps it
        # open until its own finally runs after exec returns, so the actual
        # Qt parse of the real rendered PDF is observable here.
        documents = window.findChildren(QPdfDocument)
        assert documents, "no real QPdfDocument observed while the preview was open"
        document = documents[-1]
        events.append(
            {
                "event": "preview-loaded",
                "status": document.status().name,
                "page_count": document.pageCount(),
                "page_size": [
                    round(document.pagePointSize(0).width(), 2),
                    round(document.pagePointSize(0).height(), 2),
                ],
            }
        )
        events.append({"event": "preview-dialog", "parent_is_window": self.parent() is window})
        return 0

    monkeypatch.setattr(QPrintPreviewDialog, "exec", fake_exec)
    monkeypatch.setattr("useorlose.commands.data._datetime", _FrozenExportClock)
    monkeypatch.setattr(MainWindow, "refresh", lambda self: None)
    monkeypatch.setattr(
        "useorlose_gui.main_window.load_settings",
        lambda: GuiSettings(data_dir=str(store), pdf_export_folder=str(scratch)),
    )
    window = MainWindow()
    window.backend = _RecordingBackend(store)
    window.year = 2026
    window.month = 1
    window.today = date.fromisoformat(FROZEN_DAY)

    pdf_bytes_calls: list[int] = []
    original_pdf_bytes = window._calendar_pdf_bytes

    def counted_pdf_bytes():
        pdf_bytes_calls.append(1)
        events.append({"event": "calendar-pdf-bytes"})
        return original_pdf_bytes()

    window._calendar_pdf_bytes = counted_pdf_bytes

    try:
        menus = {}
        for menu_action in window.menuBar().actions():
            menu = menu_action.menu()
            menus[menu_action.text()] = [item.text() for item in menu.actions() if not item.isSeparator()]

        # 1. Print Preview success: the real document parses the real PDF
        # in memory, and the preview stages no temporary file at all.
        staged_before = len(staged_calls)
        _trigger(window, "File", "Print Preview...")
        assert len(previews) == 1
        assert previews[0].parent() is window
        assert events[-2]["event"] == "preview-loaded"
        assert events[-2]["status"] == "Ready"
        assert events[-2]["page_count"] == 1
        assert events[-2]["page_size"] == [792.0, 612.0]
        assert len(staged_calls) == staged_before  # preview staged nothing
        # The dismissed preview leaves no QPdfDocument behind (I252-01).
        _flush_events()
        assert window.findChildren(QPdfDocument) == []

        # 2. Print Month hands the exact generated PDF to the OS printer
        # (printing still stages its own temporary PDF, removed afterwards).
        _trigger(window, "File", "Print Month...")
        assert len(printed) == 1
        assert len(staged_calls) == staged_before + 1
        assert staged_calls[-1][0] == ".pdf"

        # 3. Save Month as PDF (standard January 2026).
        _trigger(window, "File", "Save Month as PDF...")

        # 4. Trailing January 2027 keeps the display ledger year.
        window.year = 2027
        window.month = 1
        window.display_ledger_year = 2026
        window.today = date(2027, 1, 5)
        _trigger(window, "File", "Save Month as PDF...")

        # 5. Cancelled save: no render, no write.
        calls_before = len(pdf_bytes_calls)
        files_before = set(capture.iterdir())
        _trigger(window, "File", "Save Month as PDF...")
        assert len(pdf_bytes_calls) == calls_before
        assert set(capture.iterdir()) == files_before

        # 6. Failed render through Print Month: warning, nothing printed.
        def broken_pdf_bytes():
            raise OSError("synthetic renderer failure")

        window._calendar_pdf_bytes = broken_pdf_bytes
        printed_before = len(printed)
        _trigger(window, "File", "Print Month...")
        assert len(printed) == printed_before
        assert warnings[-1][0] == "Print Month"
        assert "synthetic renderer failure" in warnings[-1][1]
        window._calendar_pdf_bytes = counted_pdf_bytes

        # 7. Guarded Save destination: refused, destination intact. The
        # scenario runs against a test-owned copy of the fixture; the
        # supplied store is never the guard target (I223-01).
        window.backend.store = guarded_store
        _trigger(window, "File", "Save Month as PDF...")
        assert warnings[-1][0] == "Save Month"
        assert "outside" in warnings[-1][1]
        assert marker.read_bytes() == b"marker"
        assert _store_manifest(guarded_store) == guarded_before
        window.backend.store = store

        # 8. Preview refusal: the real loader rejects malformed PDF bytes, no
        # dialog opens, one existing warning is reported, and no temporary
        # PDF is staged or left behind. The same bytes are refused by a
        # direct document load below, so the refusal comes from the actual
        # Qt document, not a fake.
        malformed = b"not a pdf at all"
        refusal_buffer = QBuffer()
        refusal_buffer.setData(QByteArray(malformed))
        refusal_buffer.open(QIODevice.ReadOnly)
        refusal_document = QPdfDocument()
        refusal_document.load(refusal_buffer)
        assert refusal_document.status() != QPdfDocument.Status.Ready
        assert refusal_document.pageCount() == 0
        refusal_document.close()
        refusal_buffer.close()

        def malformed_pdf_bytes():
            return malformed

        window._calendar_pdf_bytes = malformed_pdf_bytes
        previews_before = len(previews)
        warnings_before = len(warnings)
        staged_before = len(staged_calls)
        _trigger(window, "File", "Print Preview...")
        assert len(previews) == previews_before
        assert len(warnings) == warnings_before + 1
        assert warnings[-1][0] == "Print Preview"
        assert warnings[-1][1] == "The month report could not be previewed."
        assert len(staged_calls) == staged_before
        window._calendar_pdf_bytes = counted_pdf_bytes
        # The refused document object does not survive either (I252-01).
        _flush_events()
        assert window.findChildren(QPdfDocument) == []

        # 9. Export Use or Lose Data through the real local CLI.
        _trigger(window, "Tools", "Export Use or Lose Data...")
        backend = window.backend
        assert backend.calls == [(["export-data", "--output", str(capture / "backup.json")], True)]
        assert infos[-1] == ("Export Use or Lose Data", "Export complete.")

        # 10. Cancelled export: the backend never runs.
        _trigger(window, "Tools", "Export Use or Lose Data...")
        assert len(backend.calls) == 1

        # Artifacts and byte equality.
        january = (capture / "january.pdf").read_bytes()
        january_2027 = (capture / "january-2027.pdf").read_bytes()
        backup_bytes = (capture / "backup.json").read_bytes()
        (capture / "printed.pdf").write_bytes(printed[0])
        assert printed[0] == january  # standard Save and print are byte-identical
        assert hashlib.sha256(january).hexdigest() == GOLDEN_CALENDAR_PDF_SHA
        assert len(january) == GOLDEN_CALENDAR_PDF_SIZE
        assert b"January 2027" in january_2027
        assert b"January 2026" not in january_2027
        archive = json.loads(backup_bytes.decode("utf-8"))
        assert archive["schema_version"] == 1
        assert archive["exported_at"] == "2026-01-16T12:00:00"
        assert archive["source_data_dir"] == str(get_default_data_dir(store))

        # Cleanup: no staged preview/print PDF survives, no export staging
        # leaked, and the store files (paths, hashes, mtimes) are untouched.
        assert list(scratch.glob("*.pdf")) == []
        assert list(capture.glob(".useorlose-export-*")) == []
        assert _store_manifest(store) == before_manifest
        # A marker that already existed in the supplied store survives the
        # whole test (I223-01): the harness never plants or replaces it.
        assert pre_existing_marker is None or (store / "evil.pdf").read_bytes() == pre_existing_marker

        if os.environ.get("I223_CAPTURE"):
            trace = {"menus": menus, "events": events}
            prefixes = [
                (str(scratch), "<TEMP>"),
                (str(capture), "<CAPTURE>"),
                (str(store), "<STORE>"),
                (str(tmp_path), "<TMP>"),
            ]
            (capture / "trace.json").write_text(
                json.dumps(_normalize_trace(trace, prefixes), indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
    finally:
        window.close()


def _image_has_non_white_ink(image: QImage) -> bool:
    """True when the rendered page contains painted (non-white) content."""
    for y in range(0, image.height(), 4):
        for x in range(0, image.width(), 4):
            color = image.pixelColor(x, y)
            if color.alpha() > 128 and (color.red() < 200 or color.green() < 200 or color.blue() < 200):
                return True
    return False


def test_i252_print_preview_native_path(monkeypatch, tmp_path):
    """The real File → Print Preview action on the native in-memory path (I252).

    The preview dialog itself runs for real: a bounded timer observes the
    modal while it is open (document status, page count and point size, a
    real page render, and a paint through a file-backed printer) and always
    dismisses it, even when an observation fails.  Two rounds prove the
    preview can close and reopen.  A spy on ``tempfile.NamedTemporaryFile``
    proves the preview stages no temporary PDF during or after the dialog;
    the pre-fix base tree fails the success check on every platform through
    that staging (and fails on native Windows before the modal exists, with
    the open-file unlink error this issue is about).  No ``QPdfDocument.load``,
    ``render``, platform or production buffer-lifetime seam is patched.  All
    rendered content comes from the synthetic calendar-2026 fixture.
    """
    _application()
    store = _store_from_env_or(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    paint_outputs = tmp_path / "paint-outputs"
    paint_outputs.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))

    warnings: list[tuple[str, str]] = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, message: warnings.append((title, message)))

    import useorlose_gui.main_window as gui_module

    printed: list[Path] = []
    monkeypatch.setattr(gui_module, "_print_file_to_os", lambda path: printed.append(Path(path)))

    staging_calls: list[tuple] = []
    real_named_temp = tempfile.NamedTemporaryFile

    def spying_named_temp(*args, **kwargs):
        staging_calls.append((args, kwargs))
        return real_named_temp(*args, **kwargs)

    monkeypatch.setattr(tempfile, "NamedTemporaryFile", spying_named_temp)

    monkeypatch.setattr(MainWindow, "refresh", lambda self: None)
    monkeypatch.setattr(
        "useorlose_gui.main_window.load_settings",
        lambda: GuiSettings(data_dir=str(store), pdf_export_folder=str(scratch)),
    )
    window = MainWindow()
    window.backend = _RecordingBackend(store)
    window.year = 2026
    window.month = 1
    window.today = date.fromisoformat(FROZEN_DAY)
    original_pdf_bytes = window._calendar_pdf_bytes

    rounds: list[dict] = []

    class _PreviewObserver(QObject):
        """Observe the real modal while it is open, then always dismiss it."""

        def __init__(self, round_number: int):
            super().__init__()
            self.round_number = round_number
            self.record: dict = {}
            self.attempts = 0
            self.timer = QTimer(self)
            self.timer.setSingleShot(True)
            self.timer.timeout.connect(self._tick)

        def begin(self) -> None:
            self.attempts = 0
            self.record = {}
            self.timer.start(PREVIEW_POLL_MS)

        def stop(self) -> None:
            self.timer.stop()

        def _tick(self) -> None:
            self.attempts += 1
            modal = QApplication.activeModalWidget()
            if modal is None:
                if self.attempts < PREVIEW_MAX_ATTEMPTS:
                    self.timer.start()
                    return
                self.record = {"event": "modal-missing", "attempts": self.attempts}
                QApplication.closeAllWindows()  # last-resort escape so the test cannot hang
                return
            try:
                assert isinstance(modal, QPrintPreviewDialog), modal
                documents = [d for d in window.findChildren(QPdfDocument) if d.status() == QPdfDocument.Status.Ready]
                assert documents, "no Ready QPdfDocument while the modal was open"
                document = documents[-1]
                assert modal.parent() is window
                assert modal.isVisible()
                assert document.pageCount() == 1
                page_size = document.pagePointSize(0)
                image = document.render(0, document.pagePointSize(0).toSize() * 2)
                assert not image.isNull()
                assert _image_has_non_white_ink(image)
                paint_file = paint_outputs / f"paint-{self.round_number}.pdf"
                printer = QPrinter(QPrinter.PrinterMode.HighResolution)
                printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
                printer.setOutputFileName(str(paint_file))
                modal.paintRequested.emit(printer)  # runs the production paint slot
                self.record = {
                    "event": "preview-observed",
                    "attempts": self.attempts,
                    "dialog": type(modal).__name__,
                    "parent_is_window": modal.parent() is window,
                    "visible": modal.isVisible(),
                    "status": document.status().name,
                    "page_count": document.pageCount(),
                    "page_size": [round(page_size.width(), 2), round(page_size.height(), 2)],
                    "render_size": [image.width(), image.height()],
                    "paint_output": paint_file.name,
                    "scratch_files_during": sorted(path.name for path in scratch.iterdir()),
                }
            except Exception as exc:  # an observation failure must still dismiss the modal
                self.record = {"event": "observation-error", "attempts": self.attempts, "error": repr(exc)}
            finally:
                modal.close()

    def run_preview_round(round_number: int) -> dict:
        observer = _PreviewObserver(round_number)
        staging_before = len(staging_calls)
        warnings_before = len(warnings)
        observer.begin()
        try:
            _trigger(window, "File", "Print Preview...")
        except Exception as exc:  # the pre-fix tree raises (staged unlink fails on Windows)
            record = {"event": "trigger-raised", "error": repr(exc)}
        else:
            record = dict(observer.record)
        finally:
            observer.stop()
        record["new_staging_calls"] = len(staging_calls) - staging_before
        record["new_warnings"] = len(warnings) - warnings_before
        rounds.append(record)
        return record

    try:
        # Round 1: the real preview opens, paints and closes.
        first = run_preview_round(1)
        assert first["event"] == "preview-observed", first
        assert first["dialog"] == "QPrintPreviewDialog"
        assert first["parent_is_window"] is True
        assert first["visible"] is True
        assert first["status"] == "Ready"
        assert first["page_count"] == 1
        assert first["page_size"] == [792.0, 612.0]
        assert first["render_size"] == [1584, 1224]
        assert first["scratch_files_during"] == []
        assert first["new_staging_calls"] == 0
        assert first["new_warnings"] == 0
        assert QApplication.activeModalWidget() is None  # the round dismissed the modal
        paint_one = paint_outputs / first["paint_output"]
        assert paint_one.stat().st_size > 0
        assert paint_one.read_bytes().startswith(b"%PDF")  # the production paint slot drew into a real device
        paint_one.unlink()
        # The dismissed preview leaves no QPdfDocument behind (I252-01): the
        # production finally destroys the document object, not just closes it.
        _flush_events()
        assert window.findChildren(QPdfDocument) == []

        # Round 2: the preview closes and reopens cleanly.
        second = run_preview_round(2)
        assert second["event"] == "preview-observed", second
        assert second["status"] == "Ready"
        assert second["page_count"] == 1
        assert second["page_size"] == [792.0, 612.0]
        assert second["render_size"] == [1584, 1224]
        assert second["scratch_files_during"] == []
        assert second["new_staging_calls"] == 0
        assert second["new_warnings"] == 0
        assert QApplication.activeModalWidget() is None
        paint_two = paint_outputs / second["paint_output"]
        assert paint_two.stat().st_size > 0
        assert paint_two.read_bytes().startswith(b"%PDF")
        paint_two.unlink()
        _flush_events()
        assert window.findChildren(QPdfDocument) == []

        # The two negative paths arm a bounded modal guard before the
        # synchronous trigger (I252-02): if a regression opens a real modal
        # there, the guard closes and records it, so the trigger returns
        # and the assertion below fails instead of hanging.

        def run_negative_preview():
            guard = _UnexpectedModalGuard()
            staging_before = len(staging_calls)
            warnings_before = len(warnings)
            guard.begin()
            try:
                _trigger(window, "File", "Print Preview...")
            finally:
                guard.stop()
            assert guard.observed == [], guard.observed  # no modal may open on this path
            return staging_before, warnings_before

        # A renderer exception still warns: no dialog, no staging.
        def broken_pdf_bytes():
            raise OSError("synthetic renderer failure")

        window._calendar_pdf_bytes = broken_pdf_bytes
        staging_before, warnings_before = run_negative_preview()
        assert len(warnings) == warnings_before + 1
        assert warnings[-1] == ("Print Preview", "synthetic renderer failure")
        assert len(staging_calls) == staging_before
        assert QApplication.activeModalWidget() is None

        # Invalid PDF bytes: the real loader refuses, no modal opens, one
        # existing warning is reported, no temporary PDF remains, and the
        # refused document object does not survive (I252-01).
        malformed = b"not a pdf at all"

        def malformed_pdf_bytes():
            return malformed

        window._calendar_pdf_bytes = malformed_pdf_bytes
        staging_before, warnings_before = run_negative_preview()
        assert len(warnings) == warnings_before + 1
        assert warnings[-1] == ("Print Preview", "The month report could not be previewed.")
        assert len(staging_calls) == staging_before
        assert QApplication.activeModalWidget() is None
        _flush_events()
        assert window.findChildren(QPdfDocument) == []
        window._calendar_pdf_bytes = original_pdf_bytes

        # Nothing ever reached the OS print adapter, and no scratch PDF
        # survives the previews.
        assert printed == []
        assert list(scratch.iterdir()) == []
        assert list(paint_outputs.iterdir()) == []
    finally:
        window.close()


def test_i252_unexpected_modal_guard_closes_and_records(monkeypatch, tmp_path):
    """The negative-path guard closes a stray modal and records it (I252-02).

    The guard polls the active modal widget on a bounded schedule.  When a
    regression opens a modal inside a negative-path trigger, the modal's
    own event loop runs the guard's poll, which must close and record it
    within the first polls so the trigger returns and the owning test can
    fail on the record instead of hanging.
    """
    _application()
    parent = QWidget()
    dialog = QPrintPreviewDialog(parent)
    guard = _UnexpectedModalGuard()
    guard.begin()
    dialog.exec()  # blocks; the guard closes it on the next poll
    guard.stop()
    assert len(guard.observed) == 1, guard.observed
    observation = guard.observed[0]
    assert observation["event"] == "unexpected-modal"
    assert observation["dialog"] == "QPrintPreviewDialog"
    assert observation["attempts"] <= 2  # caught within the bounded poll window
    assert not dialog.isVisible()
    dialog.deleteLater()
    parent.deleteLater()


def test_i252_unexpected_modal_guard_hard_stops_without_a_modal(monkeypatch, tmp_path):
    """The guard records a bounded miss and stops even when no modal appears.

    With no modal ever shown, the guard exhausts its poll budget, records
    ``no-modal-within-bound`` and closes all windows, so a trigger stuck in
    some event loop still returns instead of hanging the suite.  The
    bounded budget is exercised with a shortened schedule; a real event
    loop runs past the budget so the timer actually fires.
    """
    _application()
    parent = QWidget()
    guard = _UnexpectedModalGuard(poll_ms=5, max_attempts=3)
    guard.begin()
    loop = QEventLoop()
    QTimer.singleShot(50, loop.quit)  # slightly past the 15 ms guard budget
    loop.exec()
    guard.stop()
    assert guard.observed == [{"event": "no-modal-within-bound", "attempts": 3}], guard.observed
    parent.deleteLater()


def test_i223_report_panels_capture(monkeypatch, tmp_path):
    """The pay-period and balance panel content through the old renderers."""
    _application()
    store = _store_from_env_or(tmp_path)
    files = _fixture_files(store)
    capture = _capture_dir(tmp_path)
    capture.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(MainWindow, "refresh", lambda self: None)
    monkeypatch.setattr("useorlose_gui.main_window.load_settings", lambda: GuiSettings())
    window = MainWindow()
    try:
        view = month_view(files, {"year": 2026, "month": 1}, local_date=FROZEN_DAY)
        snapshot = dated_balance(files, {"year": 2026, "as_of": FROZEN_DAY}, local_date=FROZEN_DAY)

        window.month_json = view
        window.balance_snapshot = snapshot
        window.balance_as_of = date.fromisoformat(FROZEN_DAY)
        window.use_or_lose_json = None
        window.display_ledger_year = 2026

        window._render_pay_periods()
        window._render_balances()
        _flush_events()

        standard = {
            "pay_periods": _capture_pay_period_panels(window),
            "balances": _capture_balance_panel(window),
        }
        assert standard["pay_periods"]["group_titles"] == [
            "PP 1: 2026-01-11 to 2026-01-24",
            "PP 2: 2026-01-25 to 2026-02-07",
        ]
        assert standard["pay_periods"]["pay_date_labels"] == ["Pay date: 2026-01-30", "Pay date: 2026-02-13"]
        assert standard["pay_periods"]["footer"] == _PAY_PERIOD_USED_NOTE
        assert standard["pay_periods"]["empty_message"] is None
        assert [row[0]["text"] for row in standard["balances"]["rows"]] == ["Annual Leave", "Sick Leave"]
        assert standard["balances"]["status_message"] == standard["balances"]["tooltip"]

        # Empty month: the empty message replaces the footer and tables.
        window.month_json = dict(view, pay_periods=[])
        window._render_pay_periods()
        _flush_events()
        empty = {"pay_periods": _capture_pay_period_panels(window)}
        assert empty["pay_periods"]["empty_message"] == EMPTY_PERIODS_TEXT
        assert empty["pay_periods"]["group_titles"] == []
        assert empty["pay_periods"]["tables"] == []

        # Other column: one in-memory period carries only a comp forfeit.
        altered = json.loads(json.dumps(view))
        altered["pay_periods"][0]["movements"] = {"comp": {"forfeited": 1.005}}
        window.month_json = altered
        window._render_pay_periods()
        _flush_events()
        other = {"pay_periods": _capture_pay_period_panels(window)}
        table = other["pay_periods"]["tables"][0]
        assert table["headers"] == ["Leave Category", "Earned", "Used", "Other", "Balance"]
        comp_row = next(row for row in table["rows"] if row[0]["text"] == "Comp Time")
        assert comp_row[3]["text"] == "-1.01"
        assert comp_row[1]["text"] == "" and comp_row[2]["text"] == "" and comp_row[4]["text"] == ""

        # A second render replaces the previous rows instead of stacking.
        window._render_pay_periods()
        _flush_events()
        assert len(window.pay_period_tables) == 2
        assert window.pay_period_tables[0].rowCount() == len(table["rows"])

        if os.environ.get("I223_CAPTURE"):
            panels = {"standard": standard, "empty": empty, "other": other}
            (capture / "panels.json").write_text(json.dumps(panels, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    finally:
        window.close()


def test_i223_save_pdf_lookup_order(monkeypatch, tmp_path):
    """Save PDF resolves the protected folder only after dialog and render.

    The required order is: choose a file, render, then look up the
    protected data folder.  A fake renderer that swaps the backend's
    protected folder just before returning makes an early lookup visibly
    wrong: an early lookup would guard against the OLD folder and let the
    write land inside the new one, while the required order refuses the
    destination.  Cancel and render failure must skip the lookup entirely.
    The check runs through the old ``MainWindow.save_pdf`` entry point, so
    it applies to both source trees (I223-02).
    """
    _application()
    store_a = tmp_path / "store-a"
    store_b = tmp_path / "store-b"
    store_a.mkdir()
    store_b.mkdir()

    events: list[str] = []
    warnings: list[tuple[str, str]] = []

    class LookupBackend:
        def __init__(self):
            self.folder = store_a
            self.lookup_calls = 0

        def data_directory(self):
            self.lookup_calls += 1
            events.append("lookup")
            return self.folder

    monkeypatch.setattr(MainWindow, "refresh", lambda self: None)
    monkeypatch.setattr(
        "useorlose_gui.main_window.load_settings",
        lambda: GuiSettings(data_dir=str(store_a), pdf_export_folder=str(tmp_path)),
    )
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, message: warnings.append((title, message)))

    def build_window() -> tuple[MainWindow, LookupBackend]:
        window = MainWindow()
        backend = LookupBackend()
        window.backend = backend
        return window, backend

    # 1. Required order: dialog, then render (which swaps the protected
    # folder), then the lookup — so the swapped folder is guarded and the
    # destination inside it is refused, never written.
    window, backend = build_window()
    events.clear()
    warnings.clear()
    chosen = store_b / "chosen.pdf"

    def fake_dialog(parent, title, default, filter_):
        events.append("dialog")
        return str(chosen), "PDF files (*.pdf)"

    def swapping_renderer():
        events.append("render")
        backend.folder = store_b
        return b"%PDF-1.4 synthetic"

    monkeypatch.setattr(QFileDialog, "getSaveFileName", fake_dialog)
    window._calendar_pdf_bytes = swapping_renderer
    window.save_pdf()
    assert events == ["dialog", "render", "lookup"]
    assert backend.lookup_calls == 1
    assert warnings[-1][0] == "Save Month"
    assert "outside" in warnings[-1][1]
    assert not chosen.exists()
    window.close()

    # 2. Cancel skips the render and the lookup entirely.
    window, backend = build_window()
    events.clear()
    renders: list[int] = []

    def cancel_dialog(parent, title, default, filter_):
        events.append("dialog")
        return "", "PDF files (*.pdf)"

    monkeypatch.setattr(QFileDialog, "getSaveFileName", cancel_dialog)
    window._calendar_pdf_bytes = lambda: renders.append(1) or b"%PDF-1.4 synthetic"
    window.save_pdf()
    assert events == ["dialog"]
    assert renders == []
    assert backend.lookup_calls == 0
    window.close()

    # 3. A render failure shows the warning and skips the lookup.
    window, backend = build_window()
    events.clear()
    warnings.clear()
    never = store_b / "never.pdf"

    def failing_dialog(parent, title, default, filter_):
        events.append("dialog")
        return str(never), "PDF files (*.pdf)"

    def failing_renderer():
        events.append("render")
        raise OSError("synthetic renderer failure")

    monkeypatch.setattr(QFileDialog, "getSaveFileName", failing_dialog)
    window._calendar_pdf_bytes = failing_renderer
    window.save_pdf()
    assert events == ["dialog", "render"]
    assert backend.lookup_calls == 0
    assert warnings[-1][0] == "Save Month"
    assert "synthetic renderer failure" in warnings[-1][1]
    assert not never.exists()
    window.close()
