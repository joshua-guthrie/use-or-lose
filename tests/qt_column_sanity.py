"""Shared assertions for text-column geometry on desktop Qt tables.

Every live `QTableWidget` (and analytics `table_widget`) surface must pass
`assert_table_columns_sane`: each visible section has to be at least as wide
as both its header text and its widest body exemplar, measured with the real
resolved fonts, plus the style's own padding. Optional sanity bounds catch
wildly wrong allocations (a first column that eats most of the viewport, or a
content-sized column left at an absurd width).

The assertion is deliberately independent of Qt's own size hints: a widget
can report the full text and still paint it clipped, which is exactly the
recurring bug this guards against.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontMetrics, QTextLayout
from PySide6.QtWidgets import (
    QComboBox,
    QHeaderView,
    QStyle,
    QStyleOptionComboBox,
    QTableWidget,
    QTableWidgetItem,
)

# Logical-pixel rounding tolerance allowed between a section width and a
# measured text/padding need.
TOLERANCE_PX = 1


def _frame_padding(table: QTableWidget) -> int:
    style = table.style()
    margin = style.pixelMetric(QStyle.PM_FocusFrameHMargin, None, table)
    return margin + 1  # default delegate text margin plus the grid line


def _header_margin(table: QTableWidget) -> int:
    style = table.style()
    return style.pixelMetric(QStyle.PM_HeaderMargin, None, table.horizontalHeader())


def _sort_indicator_width(table: QTableWidget, column: int) -> int:
    header = table.horizontalHeader()
    if header.isSortIndicatorShown() and header.sortIndicatorSection() == column:
        style = table.style()
        return style.pixelMetric(QStyle.PM_HeaderMarkSize, None, header)
    return 0


def _text_advance(text: str, font: QFont) -> int:
    return QFontMetrics(font).horizontalAdvance(text)


def _item_font(table: QTableWidget, item: QTableWidgetItem) -> QFont:
    data_font = item.data(Qt.FontRole)
    return data_font if isinstance(data_font, QFont) else table.font()


def _header_font(table: QTableWidget, column: int) -> QFont:
    item = table.horizontalHeaderItem(column)
    if item is not None:
        data_font = item.data(Qt.FontRole)
        if isinstance(data_font, QFont):
            return data_font
    return table.horizontalHeader().font()


@dataclass
class ColumnNeeds:
    header: int = 0
    body: int = 0
    exemplar: str = ""
    body_font: QFont | None = None
    multiline: bool = False

    @property
    def need(self) -> int:
        return max(self.header, self.body)


def _combo_content_need(table: QTableWidget, combo: QComboBox) -> int:
    option = QStyleOptionComboBox()
    option.initFrom(combo)
    return table.style().sizeFromContents(QStyle.CT_ComboBox, option, combo.sizeHint(), combo).width()


def column_needs(table: QTableWidget, column: int, *, multiline_columns: tuple[int, ...] = ()) -> ColumnNeeds:
    """Measure this column's independent header and body text needs."""
    result = ColumnNeeds(multiline=column in multiline_columns)
    header_item = table.horizontalHeaderItem(column)
    if header_item is not None and header_item.text():
        result.header = (
            _text_advance(header_item.text(), _header_font(table, column))
            + 2 * _header_margin(table)
            + _sort_indicator_width(table, column)
        )
    for row in range(table.rowCount()):
        widget = table.cellWidget(row, column)
        if widget is not None:
            need = 0
            if isinstance(widget, QComboBox):
                need = _combo_content_need(table, widget)
            else:
                hint = widget.sizeHint()
                need = max(hint.width(), widget.minimumSizeHint().width())
            if need > result.body:
                result.body = need
                result.exemplar = f"<cell widget {type(widget).__name__}>"
                result.body_font = None
            continue
        item = table.item(row, column)
        if item is None:
            continue
        text = item.text()
        if not text:
            continue
        need = _text_advance(text, _item_font(table, item)) + 2 * _frame_padding(table)
        if need > result.body:
            result.body = need
            result.exemplar = text
            result.body_font = _item_font(table, item)
    return result


def _multiline_fits(table: QTableWidget, text: str, font: QFont, width: int, available_height: int) -> int:
    """Return the laid-out height of ``text`` wrapped to ``width`` (0 if unneeded)."""
    if width <= 0:
        return available_height + 1  # no usable width; caller reports a failure
    usable = max(0, width - 2 * _frame_padding(table))
    layout = QTextLayout(text, font)
    layout.beginLayout()
    height = 0
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(usable)
        height += line.height()
    layout.endLayout()
    return height


def _diagnostic(
    table: QTableWidget,
    column: int,
    needs: ColumnNeeds,
    viewport: int,
    mode: str,
    detail: str,
) -> str:
    header_text = ""
    header_item = table.horizontalHeaderItem(column)
    if header_item is not None:
        header_text = header_item.text()
    font = needs.body_font or table.font()
    return (
        f"column {column} ({header_text!r}): {detail} — section "
        f"{table.columnWidth(column)} px, header need {needs.header} px, body need "
        f"{needs.body} px (exemplar {needs.exemplar!r}, font {font.family()} "
        f"{font.pointSizeF()}pt), viewport {viewport} px, mode {mode}"
    )


def assert_table_columns_sane(
    table: QTableWidget,
    *,
    case_id: str,
    scroll: str = "allow",
    multiline_columns: tuple[int, ...] = (),
    max_share: dict[int, tuple[float, int]] | None = None,
    overwide_px: int = 320,
    overwide_slack: int = 96,
    stretch_columns: tuple[int, ...] = (),
) -> None:
    """Assert every visible section fits its own header and body text.

    Args:
        case_id: inventory ID (D01–D18) used in diagnostics.
        scroll: "fit" requires every section inside the viewport with no
            horizontal overflow; "allow" permits a horizontal scrollbar as long
            as each section still meets its own measured need.
        multiline_columns: columns allowed to wrap; their full text must still
            fit the actual row height at the current section width.
        max_share: sanity caps ``{column: (max_fraction_of_viewport, slack_px)}``
            for label columns (``<= max(fraction*viewport, need+slack)``).
        overwide_px/overwide_slack: content-sized sections wider than
            ``max(overwide_px, need + overwide_slack)`` are flagged, unless the
            column is in ``stretch_columns`` (a deliberate fill column).
    """
    viewport = table.viewport().width()
    for column in range(table.columnCount()):
        if table.isColumnHidden(column):
            continue
        mode = table.horizontalHeader().sectionResizeMode(column)
        mode_name = {
            QHeaderView.Interactive: "Interactive",
            QHeaderView.Stretch: "Stretch",
            QHeaderView.Fixed: "Fixed",
            QHeaderView.ResizeToContents: "ResizeToContents",
        }.get(mode, str(mode))
        needs = column_needs(table, column, multiline_columns=multiline_columns)
        section = table.columnWidth(column)

        if section + TOLERANCE_PX < needs.need:
            raise AssertionError(
                f"[{case_id}] " + _diagnostic(table, column, needs, viewport, mode_name, "section too narrow")
            )

        if needs.multiline:
            worst_row = -1
            worst_laid = 0
            for row in range(table.rowCount()):
                item = table.item(row, column)
                if item is None or not item.text():
                    continue
                laid = _multiline_fits(table, item.text(), _item_font(table, item), section, table.rowHeight(row))
                if laid > worst_laid:
                    worst_laid = laid
                    worst_row = row
            if worst_row >= 0 and worst_laid > table.rowHeight(worst_row) + TOLERANCE_PX:
                raise AssertionError(
                    f"[{case_id}] "
                    + _diagnostic(
                        table,
                        column,
                        needs,
                        viewport,
                        mode_name,
                        f"wrapped text needs {worst_laid} px height at section {section} px "
                        f"(row {worst_row} height {table.rowHeight(worst_row)} px)",
                    )
                )

        if max_share and column in max_share:
            fraction, slack = max_share[column]
            cap = max(int(fraction * viewport), needs.need + slack)
            if section > cap + TOLERANCE_PX:
                raise AssertionError(
                    f"[{case_id}] "
                    + _diagnostic(
                        table,
                        column,
                        needs,
                        viewport,
                        mode_name,
                        f"section {section} px exceeds sanity cap {cap} px "
                        f"(max {fraction:.2f} of viewport {viewport} px or need+{slack})",
                    )
                )

        if column not in stretch_columns and mode != QHeaderView.Stretch:
            cap = max(overwide_px, needs.need + overwide_slack)
            if section > cap + TOLERANCE_PX:
                raise AssertionError(
                    f"[{case_id}] "
                    + _diagnostic(
                        table,
                        column,
                        needs,
                        viewport,
                        mode_name,
                        f"section {section} px exceeds content-sized cap {cap} px",
                    )
                )

    if scroll == "fit":
        sections_total = sum(table.columnWidth(c) for c in range(table.columnCount()))
        if sections_total > viewport + TOLERANCE_PX:
            raise AssertionError(
                f"[{case_id}] horizontal overflow not allowed (scroll=fit): sections total "
                f"{sections_total} px vs viewport {viewport} px"
            )
    elif scroll == "allow":
        sections_total = sum(table.columnWidth(c) for c in range(table.columnCount()))
        if sections_total > viewport + TOLERANCE_PX:
            # The last column must be reachable by scrolling. Offscreen Qt never
            # finalizes the scrollbar range (which would clamp the header
            # offset), so set the header offset directly and verify the full
            # overflow is exposed, then restore the view.
            header = table.horizontalHeader()
            previous = header.offset()
            header.setOffset(sections_total - viewport)
            reached = header.offset()
            header.setOffset(previous)
            if reached < sections_total - viewport - TOLERANCE_PX:
                raise AssertionError(
                    f"[{case_id}] horizontal scroll cannot reach the last column: header offset "
                    f"{reached} px vs overflow {sections_total - viewport} px"
                )


def assert_table_requires_long_probe(table: QTableWidget, probe: str) -> None:
    """Ensure the table contains ``probe`` so short fixtures cannot pass."""
    for row in range(table.rowCount()):
        for column in range(table.columnCount()):
            item = table.item(row, column)
            if item is not None and probe in item.text():
                return
    raise AssertionError(f"required probe text {probe!r} missing from the table")
