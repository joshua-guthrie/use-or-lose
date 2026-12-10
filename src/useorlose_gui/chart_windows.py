"""Display, export, and print chart images from the calendar GUI."""

from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from useorlose.exporting import export_file, print_file_to_os


class LeaveChartDialog(QDialog):
    """Show one full-quality chart with viewport fitting and export actions."""

    def __init__(
        self,
        title: str,
        pixmap: QPixmap,
        parent: QWidget | None = None,
        *,
        png_bytes: bytes | None = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self._pixmap = pixmap
        self._png_bytes = png_bytes
        self._base_name = "-".join(part for part in title.lower().split()) or "leave-chart"
        backend = getattr(parent, "backend", None)
        self._data_dir = backend.data_directory() if backend else None
        self.setWindowTitle(f"{title} Chart")
        self.resize(1120, 840)

        layout = QVBoxLayout(self)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignCenter)
        self.scroll_area.setWidget(self.image_label)
        layout.addWidget(self.scroll_area, 1)

        button_row = QHBoxLayout()
        self.save_png_button = QPushButton("Save PNG...")
        self.save_png_button.clicked.connect(self.save_png)
        button_row.addWidget(self.save_png_button)
        self.print_button = QPushButton("Print...")
        self.print_button.clicked.connect(self.print_chart)
        button_row.addWidget(self.print_button)
        button_row.addStretch(1)
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(self.close)
        button_row.addWidget(self.close_button)
        layout.addLayout(button_row)
        QTimer.singleShot(0, self._fit_pixmap_to_viewport)

    def showEvent(self, event: QEvent) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self._fit_pixmap_to_viewport)

    def resizeEvent(self, event: QEvent) -> None:
        super().resizeEvent(event)
        QTimer.singleShot(0, self._fit_pixmap_to_viewport)

    def _fit_pixmap_to_viewport(self) -> None:
        viewport_size = self.scroll_area.viewport().size()
        if viewport_size.width() <= 0 or viewport_size.height() <= 0:
            return
        self.image_label.setPixmap(self._pixmap.scaled(viewport_size, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def save_png(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Chart as PNG",
            f"{self._base_name}.png",
            "PNG files (*.png)",
        )
        if not path:
            return
        data = self._png_bytes
        if data is None:
            QMessageBox.warning(self, "Save Chart", "This chart has no shared renderer output to save.")
            return
        try:
            with export_file(Path(path), self._data_dir) as destination:
                destination.write_bytes(data)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Save Chart", str(exc))

    def print_chart(self) -> None:
        data = self._png_bytes
        if data is None:
            QMessageBox.warning(self, "Print Chart", "This chart has no shared renderer output to print.")
            return
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as handle:
            handle.write(data)
            path = Path(handle.name)
        try:
            print_file_to_os(path)
        except OSError as exc:
            QMessageBox.warning(self, "Print Chart", f"Could not send the chart to the printer: {exc}")
        finally:
            path.unlink(missing_ok=True)
