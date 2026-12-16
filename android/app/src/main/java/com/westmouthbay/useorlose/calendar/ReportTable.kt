package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.TextMeasurer
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.TextUnitType
import androidx.compose.ui.unit.sp


/** The horizontal gap between table columns (breathing room for wrapped headers). */
private val ColumnGap = 8.dp

/**
 * The readability floor for the data-cell auto-fit (issue #127): a cell never
 * shrinks below this size; if its text still overflows at the floor it
 * ellipsizes on one line instead of wrapping.
 */
private val TableCellMinFontSize = 10.sp

/** The auto-fit step: half a point down per measurement retry. */
private const val TableCellFitStepSp = 0.5f

/**
 * A bordered data table whose column headers line up with the data columns
 * beneath them (issue #82). Every row is a list of cell strings, one per
 * column; [headers] supplies the same number of header labels (an empty list
 * renders no header row).
 *
 * The first [labelColumnCount] columns are row labels (left-aligned); the
 * remaining columns are values (right-aligned under their headers).
 *
 * Width modes:
 *
 *  * Fill mode (the default): label columns take a fixed [labelColumnWidth]
 *    and the value columns share the remaining panel width, so the whole table
 *    fits the card with no scroller. With [labelSizedToContent] the single
 *    label column instead hugs its own text (the key/value summary look) and
 *    the value column takes the remainder, right-aligned.
 *  * Scroll mode ([horizontalScroll] = true): every column takes a fixed width
 *    and the table scrolls horizontally under a small drawn scrollbar, used
 *    only when a table genuinely cannot fit the card.
 *
 * Data cells auto-fit their font to the cell width (issue #127): when the
 * text no longer fits one line — a large system text scale or long values —
 * the size steps down until it fits, never below [TableCellMinFontSize]; past
 * the floor the line ellipsizes. When the text already fits at the base size
 * nothing changes, so the default-scale layout is pixel-for-pixel as before.
 * Header cells keep the table's designed wrap (up to three lines in fill
 * mode), so wide seasonality headers still read fully at the default scale.
 *
 * Issue #127 follow-up: in the one-label / one-value fill shape, the label
 * column *yields* to its text. A date like "2026-01-24" at the 2.0 font
 * scale cannot fit the fixed column at any size above the floor (10 sp
 * renders ~295 px wide there vs a 242 px column), so the fixed width
 * guaranteed an ellipsis. The column now keeps [labelColumnWidth] when the
 * fitted text fits it (default scale unchanged) and grows — up to the width
 * that still leaves the value column room for its own floor-sized text —
 * so the full label stays visible. Tables with several value columns keep
 * the fixed width: the same yield would crowd the values below their floor.
 */
@Composable
fun ReportTable(
    headers: List<String>,
    rows: List<List<String>>,
    modifier: Modifier = Modifier,
    horizontalScroll: Boolean = false,
    labelColumnCount: Int = 1,
    labelColumnWidth: Dp = 88.dp,
    valueColumnWidth: Dp = 96.dp,
    labelSizedToContent: Boolean = false,
    rowTestTags: List<String?>? = null,
) {
    val columnCount = headers.size.coerceAtLeast(rows.maxOfOrNull { it.size } ?: 0)
    val valueCount = (columnCount - labelColumnCount).coerceAtLeast(0)
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(12.dp),
        modifier = modifier.fillMaxWidth(),
    ) {
        Column(modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp)) {
            val scrollState = rememberScrollState()
            BoxWithConstraints(modifier = Modifier.fillMaxWidth()) {
                val contentPx = constraints.maxWidth
                val density = LocalDensity.current
                val dataStyle = MaterialTheme.typography.bodyLarge
                val textMeasurer = rememberTextMeasurer()
                // The fill-mode label column width: fixed by default, grown
                // for the one-label / one-value shape when the fitted label
                // text needs it (issue #127 follow-up).
                val resolvedLabelWidth = remember(
                    rows, headers, contentPx, dataStyle,
                    horizontalScroll, labelSizedToContent, labelColumnWidth,
                ) {
                    if (!horizontalScroll && !labelSizedToContent &&
                        labelColumnCount == 1 && valueCount == 1
                    ) {
                        resolveFillLabelWidthPx(
                            labelTexts = rows.mapNotNull { it.getOrNull(0) },
                            valueTexts = rows.mapNotNull { it.getOrNull(1) },
                            style = dataStyle,
                            minLabelPx = with(density) { labelColumnWidth.roundToPx() },
                            contentPx = contentPx,
                            gapPx = with(density) { ColumnGap.roundToPx() },
                            textMeasurer = textMeasurer,
                        ).let { with(density) { it.toDp() } }
                    } else {
                        labelColumnWidth
                    }
                }
                val content: @Composable () -> Unit = {
                    if (headers.isNotEmpty()) {
                        ReportTableRow(
                            cells = headers,
                            isHeader = true,
                            horizontalScroll = horizontalScroll,
                            labelColumnCount = labelColumnCount,
                            labelColumnWidth = resolvedLabelWidth,
                            valueColumnWidth = valueColumnWidth,
                            labelSizedToContent = labelSizedToContent,
                            // Disambiguates the header cells from selector
                            // labels that share the same short text (I136).
                            rowTag = "report_table_header",
                        )
                        HorizontalDivider(
                            modifier = if (horizontalScroll) {
                                Modifier
                                    .width(
                                        labelColumnWidth * labelColumnCount +
                                            valueColumnWidth * valueCount +
                                            ColumnGap * (columnCount - 1).coerceAtLeast(0),
                                    )
                                    .padding(vertical = 6.dp)
                            } else {
                                Modifier
                                    .fillMaxWidth()
                                    .padding(vertical = 6.dp)
                            },
                        )
                    }
                    rows.forEachIndexed { index, cells ->
                        ReportTableRow(
                            cells = cells,
                            isHeader = false,
                            horizontalScroll = horizontalScroll,
                            labelColumnCount = labelColumnCount,
                            labelColumnWidth = resolvedLabelWidth,
                            valueColumnWidth = valueColumnWidth,
                            labelSizedToContent = labelSizedToContent,
                            rowTag = rowTestTags?.getOrNull(index),
                        )
                    }
                }
                if (horizontalScroll) {
                    // The scrollbar sits at the top of the card, before the
                    // scrollable header + body, so it stays visible no matter how
                    // tall the table grows (a bottom bar would fall below the
                    // fold inside the vertical report pane).
                    ReportTableScrollbar(scrollState)
                    Spacer(Modifier.height(6.dp))
                    Column(modifier = Modifier.horizontalScroll(scrollState)) {
                        content()
                    }
                } else {
                    // The header + rows must stack vertically; the outer
                    // BoxWithConstraints (the width scope) stacks its children,
                    // so the fill-mode content keeps its own Column.
                    Column {
                        content()
                    }
                }
            }
        }
    }
}

/**
 * The natural single-line width of [text] in [style], measured unconstrained
 * (the full string, never ellipsized).
 */
private fun naturalTextWidthPx(
    text: String,
    style: TextStyle,
    textMeasurer: TextMeasurer,
): Int = textMeasurer.measure(
    text = text,
    style = style,
    overflow = TextOverflow.Clip,
    softWrap = false,
    maxLines = 1,
    constraints = Constraints(),
).size.width

/**
 * The fill-mode label column width for the one-label / one-value table
 * shape (issue #127 follow-up). The image review of the first fix found the
 * balance dates still ellipsized at the 2.0 font scale. The fit measurement
 * was correct — "2026-01-24" at the 10 sp floor needs about 295 px while
 * the fixed 88 dp column holds 242 px, so no size above the floor fits it.
 * The column therefore yields to its text: it keeps [minLabelPx] whenever
 * the fitted text fits that width (the default-scale layout is unchanged)
 * and grows up to the width that still leaves the value column room for its
 * own floor-sized text ([contentPx] minus the widest value at the floor
 * minus one column gap). Growth is limited to this table shape; with
 * several value columns the same yield would crowd the values below their
 * floor, so those tables keep the fixed width.
 */
private fun resolveFillLabelWidthPx(
    labelTexts: List<String>,
    valueTexts: List<String>,
    style: TextStyle,
    minLabelPx: Int,
    contentPx: Int,
    gapPx: Int,
    textMeasurer: TextMeasurer,
): Int {
    if (labelTexts.isEmpty()) return minLabelPx
    val floorValuePx = valueTexts.maxOfOrNull { text ->
        naturalTextWidthPx(text, style.copy(fontSize = TableCellMinFontSize.value.sp), textMeasurer)
    } ?: 0
    val capPx = (contentPx - floorValuePx - gapPx).coerceAtLeast(minLabelPx)
    var neededPx = minLabelPx
    for (text in labelTexts) {
        val fitted = fitCellFontSize(text, style, capPx, textMeasurer)
        neededPx = maxOf(
            neededPx,
            naturalTextWidthPx(text, style.copy(fontSize = fitted.sp), textMeasurer),
        )
    }
    return minOf(neededPx, capPx)
}

/**
 * A minimal drawn horizontal scrollbar. The foundation `HorizontalScrollbar`
 * composable is absent from this Compose line, so this draws a 4 dp track with
 * a thumb whose width and offset follow the scroll fraction, so a wide table
 * visibly reads as scrollable.
 *
 * The track renders unconditionally (a stable affordance); the thumb appears
 * once the scroll geometry is populated — `ScrollState.viewportSize` and
 * `maxValue` are set on the first measure pass, so reading them here
 * recomposes the thumb when they land.
 */
@Composable
private fun ReportTableScrollbar(scrollState: androidx.compose.foundation.ScrollState) {
    val density = LocalDensity.current
    val viewportPx = scrollState.viewportSize
    val maxPx = scrollState.maxValue
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .height(4.dp)
            .clip(RoundedCornerShape(2.dp))
            .background(MaterialTheme.colorScheme.outlineVariant)
            .testTag("report_table_scrollbar"),
    ) {
        if (viewportPx > 0 && maxPx > 0 && maxPx != Int.MAX_VALUE) {
            val contentPx = viewportPx + maxPx
            val thumbWidthPx = (viewportPx.toFloat() * viewportPx / contentPx).coerceAtLeast(32f)
            val maxOffsetPx = (viewportPx - thumbWidthPx).coerceAtLeast(0f)
            val offsetPx = (scrollState.value.toFloat() / maxPx.toFloat()) * maxOffsetPx
            Box(
                modifier = Modifier
                    .offset(x = with(density) { offsetPx.toDp() })
                    .width(with(density) { thumbWidthPx.toDp() })
                    .fillMaxHeight()
                    .clip(RoundedCornerShape(2.dp))
                    .background(MaterialTheme.colorScheme.primary),
            )
        }
    }
}

@Composable
private fun ReportTableRow(
    cells: List<String>,
    isHeader: Boolean,
    horizontalScroll: Boolean,
    labelColumnCount: Int,
    labelColumnWidth: Dp,
    valueColumnWidth: Dp,
    labelSizedToContent: Boolean,
    rowTag: String? = null,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .then(if (rowTag != null) Modifier.testTag(rowTag) else Modifier),
        horizontalArrangement = Arrangement.spacedBy(ColumnGap),
        verticalAlignment = androidx.compose.ui.Alignment.CenterVertically,
    ) {
        // A for loop (not forEach) keeps the Row's RowScope receiver so the
        // weight modifier resolves in fill mode.
        for (index in cells.indices) {
            val text = cells[index]
            val isLabel = index < labelColumnCount
            val cellModifier = when {
                horizontalScroll -> Modifier.width(if (isLabel) labelColumnWidth else valueColumnWidth)
                labelSizedToContent && isLabel -> Modifier
                isLabel -> Modifier.width(labelColumnWidth)
                else -> Modifier.weight(1f)
            }
            ReportTableCell(
                text = text,
                isHeader = isHeader,
                horizontalScroll = horizontalScroll,
                textAlign = if (isLabel) TextAlign.Start else TextAlign.End,
                hugContent = labelSizedToContent && isLabel,
                modifier = cellModifier,
            )
        }
    }
}

/**
 * One table cell.
 *
 * Header cells keep the table's designed wrap: up to three lines in fill mode
 * (wide seasonality headers like "Future scheduled" read fully over two
 * lines at the default scale), one line in scroll mode.
 *
 * Data cells auto-fit (issue #127): the text is measured against the cell
 * width and the font size steps down [TableCellFitStepSp] at a time from the
 * base style until the text lays out on a single line, never below
 * [TableCellMinFontSize]. If it still overflows at the floor the line
 * ellipsizes (allowed by the issue for genuinely un-fit-able cells). When the
 * text already fits at the base size the rendered size equals the base size,
 * so the default-scale layout is unchanged. The line height scales with the
 * fitted size so shrunken rows stay compact instead of carrying the base
 * size's taller line box.
 */
@Composable
private fun ReportTableCell(
    text: String,
    isHeader: Boolean,
    horizontalScroll: Boolean,
    textAlign: TextAlign,
    hugContent: Boolean,
    modifier: Modifier = Modifier,
) {
    val baseStyle =
        if (isHeader) MaterialTheme.typography.titleSmall else MaterialTheme.typography.bodyLarge
    val color = if (isHeader) {
        MaterialTheme.colorScheme.onSurfaceVariant
    } else {
        MaterialTheme.colorScheme.onSurface
    }
    val padded = modifier.padding(vertical = 3.dp)
    if (isHeader) {
        Text(
            text = text,
            style = baseStyle,
            color = color,
            textAlign = textAlign,
            // Scroll mode uses fixed widths, so header cells stay on a single
            // line; fill mode still lets headers wrap under the data columns.
            maxLines = if (horizontalScroll) 1 else 3,
            overflow = TextOverflow.Ellipsis,
            modifier = padded,
        )
        return
    }
    val textMeasurer = rememberTextMeasurer()
    BoxWithConstraints(modifier = padded) {
        val maxWidth = constraints.maxWidth
        val fontSize = remember(text, baseStyle, maxWidth) {
            fitCellFontSize(text, baseStyle, maxWidth, textMeasurer)
        }
        val fittedStyle = baseStyle.copy(fontSize = fontSize.sp).let { style ->
            if (baseStyle.fontSize.type == TextUnitType.Sp && baseStyle.lineHeight.type == TextUnitType.Sp && baseStyle.fontSize.value > 0f) {
                style.copy(lineHeight = (baseStyle.lineHeight.value * fontSize / baseStyle.fontSize.value).sp)
            } else {
                style
            }
        }
        Text(
            text = text,
            style = fittedStyle,
            color = color,
            textAlign = textAlign,
            maxLines = 1,
            softWrap = false,
            overflow = TextOverflow.Ellipsis,
            // The sized/weighted cells fill their column (right-aligned
            // values stay flush with the column edge); the key/value label
            // cell hugs its text as before.
            modifier = if (hugContent) Modifier else Modifier.fillMaxWidth(),
        )
    }
}

/**
 * The fitted font size (in sp) for one data cell: the largest size, from the
 * base style down to [TableCellMinFontSize], whose single-line layout has no
 * visual overflow at [maxWidth]; the floor when even the minimum overflows
 * (the rendered line ellipsizes in that case).
 */
private fun fitCellFontSize(
    text: String,
    style: TextStyle,
    maxWidth: Int,
    textMeasurer: TextMeasurer,
): Float {
    val baseSize = style.fontSize.value
    val minSize = minOf(TableCellMinFontSize.value, baseSize)
    var size = baseSize
    var fitted = minSize
    while (size >= minSize) {
        val measured = textMeasurer.measure(
            text = text,
            style = style.copy(fontSize = size.sp),
            overflow = TextOverflow.Ellipsis,
            softWrap = false,
            maxLines = 1,
            constraints = Constraints(maxWidth = maxWidth),
        )
        if (!measured.hasVisualOverflow) {
            fitted = size
            break
        }
        size -= TableCellFitStepSp
    }
    return fitted
}
