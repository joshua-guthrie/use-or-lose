package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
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
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

/** The horizontal gap between table columns (breathing room for wrapped headers). */
private val ColumnGap = 8.dp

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
            val content: @Composable () -> Unit = {
                if (headers.isNotEmpty()) {
                    ReportTableRow(
                        cells = headers,
                        isHeader = true,
                        horizontalScroll = horizontalScroll,
                        labelColumnCount = labelColumnCount,
                        labelColumnWidth = labelColumnWidth,
                        valueColumnWidth = valueColumnWidth,
                        labelSizedToContent = labelSizedToContent,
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
                        labelColumnWidth = labelColumnWidth,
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
                content()
            }
        }
    }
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
            Text(
                text = text,
                style = if (isHeader) MaterialTheme.typography.titleSmall else MaterialTheme.typography.bodyLarge,
                color = if (isHeader) {
                    MaterialTheme.colorScheme.onSurfaceVariant
                } else {
                    MaterialTheme.colorScheme.onSurface
                },
                textAlign = if (isLabel) TextAlign.Start else TextAlign.End,
                // Scroll mode uses fixed widths, so data cells stay on a single
                // line (no row ballooning from wrapped dates); fill mode still
                // lets cells wrap under large text.
                maxLines = if (isHeader) 3 else if (horizontalScroll) 1 else 2,
                overflow = TextOverflow.Ellipsis,
                modifier = cellModifier.padding(vertical = 3.dp),
            )
        }
    }
}
