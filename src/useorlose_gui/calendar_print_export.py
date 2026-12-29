"""Print, preview, PDF save and backup export actions for the calendar window.

The window's action methods delegate here so the shared renderer call,
dialog choreography, error boundaries and file staging stay in one place.
Every Qt dialog keeps the window as its parent; the window passes bound
callbacks and values rather than this module importing ``MainWindow`` or
probing the window's internals (issue #223).
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QPainter
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPrintSupport import QPrinter, QPrintPreviewDialog
from PySide6.QtWidgets import QFileDialog, QMessageBox, QWidget

from useorlose.exporting import export_file, external_export_destination
from useorlose.read_api import ReadApiError
from useorlose.render import render_calendar_pdf

from .backend import BackendError

__all__ = ["calendar_pdf_bytes", "export_backup", "print_month", "print_preview", "save_pdf"]


def calendar_pdf_bytes(
    snapshot_files: Callable[[], dict[str, Any]],
    year: int,
    month: int,
    *,
    local_date: str,
    first_weekday: int,
    calendar_year: int,
) -> bytes:
    """Render the displayed month to the shared US Letter calendar PDF.

    ``snapshot_files`` is the window's locked snapshot callback (selection
    and session checks stay in the window).  ``year`` selects the ledger
    while ``calendar_year`` selects the displayed calendar year, exactly
    like the window's previous call.
    """
    files = snapshot_files()
    return render_calendar_pdf(
        files,
        year,
        month,
        local_date=local_date,
        first_weekday=first_weekday,
        calendar_year=calendar_year,
    )


def print_preview(parent: QWidget, pdf_bytes: Callable[[], bytes]) -> None:
    """Preview the rendered month in a Qt print-preview dialog.

    ``pdf_bytes`` is the window's ``_calendar_pdf_bytes`` callback, so
    render errors surface through the same seam as before.  The generated
    PDF stays in memory for the dialog's lifetime: the document loads the
    bytes through a read-only ``QBuffer`` instead of a temporary file,
    because native Windows refuses to delete a staged PDF while the
    document still holds it open (issue #252).  The preview paints page
    one at the dialog's print size, and the document object itself is
    destroyed after every attempt so repeated previews never accumulate
    documents.
    """
    try:
        data = pdf_bytes()
    except (ReadApiError, OSError, ValueError, BackendError) as exc:
        QMessageBox.warning(parent, "Print Preview", str(exc))
        return
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    if not buffer.open(QIODevice.ReadOnly):
        QMessageBox.warning(parent, "Print Preview", "The month report could not be previewed.")
        return
    document = QPdfDocument(parent)
    try:
        document.load(buffer)
        if document.status() != QPdfDocument.Status.Ready or document.pageCount() < 1:
            QMessageBox.warning(parent, "Print Preview", "The month report could not be previewed.")
            return
        preview = QPrintPreviewDialog(parent)

        def _paint(printer: QPrinter) -> None:
            image = document.render(0, document.pagePointSize(0).toSize() * 2)
            painter = QPainter(printer)
            try:
                target = printer.pageLayout().paintRectPixels(printer.resolution())
                scaled = image.scaled(target.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
                painter.drawImage(
                    target.x() + max(0, (target.width() - scaled.width()) // 2),
                    target.y() + max(0, (target.height() - scaled.height()) // 2),
                    scaled,
                )
            finally:
                painter.end()

        preview.paintRequested.connect(_paint)
        preview.exec()
    finally:
        # Close the document before the device it reads from, on every exit:
        # rejected input, renderer failure, dialog dismissal and error paths.
        # close() alone leaves the Qt object parented to the window, so the
        # document object itself is then destroyed: deleteLater() removes it
        # once control returns to the event loop, keeping a long-lived
        # Calendar window from accumulating one QPdfDocument per attempt.
        document.close()
        buffer.close()
        document.deleteLater()


def print_month(parent: QWidget, pdf_bytes: Callable[[], bytes], print_file: Callable[[Path], None]) -> None:
    """Send the rendered month to the operating system's print queue.

    ``pdf_bytes`` is the window's ``_calendar_pdf_bytes`` callback and
    ``print_file`` the window's module-level ``_print_file_to_os``
    adapter, so the existing test seams keep intercepting both.  The OS
    printer receives the exact generated PDF, never preview raster data.
    """
    try:
        data = pdf_bytes()
    except (ReadApiError, OSError, ValueError, BackendError) as exc:
        QMessageBox.warning(parent, "Print Month", str(exc))
        return
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as handle:
        handle.write(data)
        path = Path(handle.name)
    try:
        print_file(path)
    except OSError as exc:
        QMessageBox.warning(parent, "Print Month", f"Could not send the month report to the printer: {exc}")
    finally:
        path.unlink(missing_ok=True)


def save_pdf(
    parent: QWidget,
    default: str,
    pdf_bytes: Callable[[], bytes],
    data_dir_resolver: Callable[[], Path | None],
) -> None:
    """Save the rendered month through the guarded export staging.

    The protected data directory is resolved by ``data_dir_resolver``
    only after file selection and rendering, the same point as before;
    ``export_file`` keeps its temporary staging semantics.
    """
    path, _ = QFileDialog.getSaveFileName(parent, "Save Month as PDF", default, "PDF files (*.pdf)")
    if not path:
        return
    try:
        data = pdf_bytes()
        data_dir = data_dir_resolver()
        with export_file(path, data_dir) as destination:
            destination.write_bytes(data)
    except (ReadApiError, OSError, ValueError, BackendError) as exc:
        QMessageBox.warning(parent, "Save Month", str(exc))


def export_backup(
    parent: QWidget,
    data_directory: Callable[[], Path],
    run_text: Callable[..., str],
) -> None:
    """Export a backup archive outside the protected data folder.

    ``data_directory`` and ``run_text`` are the window's backend
    callbacks; the destination guard and the CLI transport stay exactly
    as before, including the ``readonly=True`` flag.
    """
    path, _ = QFileDialog.getSaveFileName(
        parent, "Save Backup Outside the Data Folder", "useorlose_backup.json", "JSON files (*.json)"
    )
    if not path:
        return
    try:
        external_export_destination(path, data_directory())
        run_text(["export-data", "--output", path], readonly=True)
    except (BackendError, ValueError, OSError) as exc:
        QMessageBox.warning(parent, "Export Failed", str(exc))
        return
    QMessageBox.information(parent, "Export Use or Lose Data", "Export complete.")
