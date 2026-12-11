package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

/**
 * A bordered data table whose column headers line up with the data columns
 * beneath them (issue #82). Every row is a list of cell strings, one per
 * column; [headers] supplies the same number of header labels (an empty list
 * renders no header row).
 *
 * Two width modes:
 *
 *  * Fill mode (the default): the label column and the value columns share
 *    the panel width so short tables use the available space without a
 *    scroller.
 *  * Scroll mode ([horizontalScroll] = true): columns get fixed widths and the
 *    whole table scrolls horizontally, so an over-wide table scrolls instead
 *    of squeezing. This keeps the chart image above it fixed while the data
 *    pane scrolls on its own.
 *
 * The first column is the row label and is left-aligned; every other column
 * is right-aligned, matching its header. Header cells use [titleSmall] in the
 * onSurfaceVariant color and may wrap to three lines; data cells use
 * [bodyLarge] and may wrap to two.
 */
@Composable
fun ReportTable(
    headers: List<String>,
    rows: List<List<String>>,
    modifier: Modifier = Modifier,
    horizontalScroll: Boolean = false,
    labelColumnWidth: Dp = 140.dp,
    valueColumnWidth: Dp = 104.dp,
    rowTestTags: List<String?>? = null,
) {
    val columnCount = headers.size.coerceAtLeast(rows.maxOfOrNull { it.size } ?: 0)
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(12.dp),
        modifier = modifier.fillMaxWidth(),
    ) {
        Column(modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp)) {
            val content: @Composable () -> Unit = {
                if (headers.isNotEmpty()) {
                    ReportTableRow(
                        cells = headers,
                        isHeader = true,
                        horizontalScroll = horizontalScroll,
                        labelColumnWidth = labelColumnWidth,
                        valueColumnWidth = valueColumnWidth,
                    )
                    HorizontalDivider(
                        modifier = if (horizontalScroll) {
                            Modifier
                                .width(labelColumnWidth + valueColumnWidth * (columnCount - 1).coerceAtLeast(0))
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
                        labelColumnWidth = labelColumnWidth,
                        valueColumnWidth = valueColumnWidth,
                        rowTag = rowTestTags?.getOrNull(index),
                    )
                }
            }
            if (horizontalScroll) {
                Column(modifier = Modifier.horizontalScroll(rememberScrollState())) {
                    content()
                }
            } else {
                content()
            }
        }
    }
}

@Composable
private fun ReportTableRow(
    cells: List<String>,
    isHeader: Boolean,
    horizontalScroll: Boolean,
    labelColumnWidth: Dp,
    valueColumnWidth: Dp,
    rowTag: String? = null,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .then(if (rowTag != null) Modifier.testTag(rowTag) else Modifier),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        // A for loop (not forEach) keeps the Row's RowScope receiver so the
        // weight modifier resolves in fill mode.
        for (index in cells.indices) {
            val text = cells[index]
            val alignEnd = index > 0
            val cellModifier = if (horizontalScroll) {
                Modifier.width(if (index == 0) labelColumnWidth else valueColumnWidth)
            } else {
                Modifier.weight(if (index == 0) 1.4f else 1f)
            }
            Box(
                modifier = cellModifier.padding(vertical = 3.dp),
                contentAlignment = if (alignEnd) Alignment.CenterEnd else Alignment.CenterStart,
            ) {
                Text(
                    text = text,
                    style = if (isHeader) MaterialTheme.typography.titleSmall else MaterialTheme.typography.bodyLarge,
                    color = if (isHeader) {
                        MaterialTheme.colorScheme.onSurfaceVariant
                    } else {
                        MaterialTheme.colorScheme.onSurface
                    },
                    maxLines = if (isHeader) 3 else 2,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
    }
}
