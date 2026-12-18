package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextMeasurer
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R

/**
 * The bespoke Month report table (issue #145): one grid per pay-period card
 * (Leave Type | Earned | Used | At Close) and one for Today's balances
 * (Leave Type | Balance). The shared [ReportTable] keeps its fill/auto-fit
 * policies for the chart tables; this month-only table instead resolves its
 * own column widths from the actual fixture text (see
 * [resolveMonthReportColumnWidths]) and lets header and label cells wrap.
 * Only the month report presentation may call these composables.
 */

/** The horizontal gap between table columns. */
internal val MonthReportColumnGap = 8.dp

/** The period grid's column floors in dp (Leave Type, Earned, Used, At Close). */
internal val MonthReportPeriodColumnFloorsDp = listOf(112.dp, 56.dp, 56.dp, 64.dp)

/** The Today grid's column floors in dp (Leave Type, Balance). */
internal val MonthReportTodayColumnFloorsDp = listOf(112.dp, 72.dp)

/** The period grid's spare-width shares: 2:1:1:1, residual to Leave Type. */
internal val MonthReportPeriodSpareWeights = listOf(2, 1, 1, 1)

/** The Today grid's spare-width shares: everything to the label column. */
internal val MonthReportTodaySpareWeights = listOf(1, 0)

/**
 * One column of a month report grid: its cell-tag id, its header string and
 * the rendered cell strings, one per data row (row labels for the label
 * column, formatted figures for the others).
 */
internal data class MonthReportColumnSpec(
    val id: String,
    val header: String,
    val isLabel: Boolean,
    val values: List<String>,
)

/** One data row of a month report grid. */
internal data class MonthReportTableRow(
    /** The category key: the row's test tag is `<card>_row_<categoryKey>`. */
    val categoryKey: String,
    /** The full category label rendered in the Leave Type cell. */
    val label: String,
    /** The rendered cell texts after the label, in column order. */
    val values: List<String>,
    /**
     * The spoken amounts for the `report_month_value_a11y` description, in
     * the same order as [values]. Today passes its amount without the
     * rendered " h" suffix so TalkBack does not say the unit twice.
     */
    val a11yAmounts: List<String> = values,
)

/**
 * The resolved pixel widths for one month report grid, one per column in
 * order (issue #145). Every column starts from its dp floor and grows to
 * fit the measured text: the label column to the longest
 * whitespace-delimited word in its labels and header (each word measured in
 * the style it renders in), the numeric columns to the widest entire
 * formatted value and the widest header word. Measured needs get 1 px for
 * rounding. Spare width is shared by [spareWeights] with the residual going
 * to the label column; when the floors already exceed [contentPx] they
 * become the content width and the grid pans horizontally.
 */
internal fun resolveMonthReportColumnWidths(
    columns: List<MonthReportColumnSpec>,
    floorsDp: List<Dp>,
    spareWeights: List<Int>,
    contentPx: Int,
    density: Density,
    headerStyle: TextStyle,
    valueStyle: TextStyle,
    textMeasurer: TextMeasurer,
): List<Int> {
    val gapPx = with(density) { MonthReportColumnGap.roundToPx() }
    val widths = columns.mapIndexed { index, column ->
        val floorPx = with(density) { floorsDp.getOrElse(index) { 0.dp }.roundToPx() }
        val measuredPx = if (column.isLabel) {
            maxOf(
                widestWordPx(column.values, valueStyle, textMeasurer),
                widestWordPx(listOf(column.header), headerStyle, textMeasurer),
            )
        } else {
            maxOf(
                column.values.maxOfOrNull { measureTextPx(it, valueStyle, textMeasurer) } ?: 0,
                widestWordPx(listOf(column.header), headerStyle, textMeasurer),
            )
        }
        maxOf(floorPx, measuredPx + 1)
    }.toMutableList()
    val totalGaps = gapPx * (columns.size - 1).coerceAtLeast(0)
    val spare = contentPx - totalGaps - widths.sum()
    if (spare <= 0) return widths
    val totalWeight = spareWeights.sum()
    var allocated = 0
    for (index in widths.indices) {
        if (index == 0) continue
        val weight = spareWeights.getOrElse(index) { 0 }
        val share = if (totalWeight == 0) 0 else spare * weight / totalWeight
        widths[index] = widths[index] + share
        allocated += share
    }
    widths[0] = widths[0] + (spare - allocated)
    return widths
}

/** The natural single-line width of [text] in [style], measured unconstrained. */
private fun measureTextPx(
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

/** The widest whitespace-delimited word across [texts], in [style]. */
private fun widestWordPx(
    texts: List<String>,
    style: TextStyle,
    textMeasurer: TextMeasurer,
): Int = texts.asSequence()
    .flatMap { it.split(WHITESPACE).asSequence() }
    .filter { it.isNotEmpty() }
    .maxOfOrNull { measureTextPx(it, style, textMeasurer) } ?: 0

private val WHITESPACE = Regex("\\s+")

/**
 * One month report grid. The header row and every data row share the
 * resolved [widthsPx] so all rows line up at the same column starts. When
 * the resolved columns do not fit [contentPx], [scrollHint] renders above
 * the grid and the header, dividers and rows pan together in one horizontal
 * scroller ([cardTag]_scroll); otherwise no scroll affordance is attached.
 */
@Composable
internal fun MonthReportTable(
    columns: List<MonthReportColumnSpec>,
    rows: List<MonthReportTableRow>,
    widthsPx: List<Int>,
    contentPx: Int,
    cardTag: String,
    scrollHint: String,
    modifier: Modifier = Modifier,
) {
    val density = LocalDensity.current
    val gapPx = with(density) { MonthReportColumnGap.roundToPx() }
    val totalWidthPx = widthsPx.sum() + gapPx * (columns.size - 1).coerceAtLeast(0)
    val overflows = totalWidthPx > contentPx
    // Inside the horizontal scroller the content column is unbounded, so a
    // plain fillMaxWidth divider collapses to nothing; pin the dividers to
    // the resolved grid width so they pan with the rows (issue #145 visual
    // review).
    val dividerWidth = with(density) { totalWidthPx.toDp() }
    val headerRowTag = "${cardTag}_header"
    val content: @Composable () -> Unit = {
        MonthReportHeaderRow(columns, widthsPx, headerRowTag)
        HorizontalDivider(modifier = Modifier.width(dividerWidth).padding(vertical = 6.dp))
        rows.forEachIndexed { index, row ->
            MonthReportDataRow(
                row = row,
                columns = columns,
                widthsPx = widthsPx,
                rowTag = "${cardTag}_row_${row.categoryKey}",
            )
            if (index < rows.lastIndex) {
                HorizontalDivider(
                    color = MaterialTheme.colorScheme.outlineVariant,
                    modifier = Modifier.width(dividerWidth),
                )
            }
        }
    }
    if (overflows) {
        val scrollState = rememberScrollState()
        Text(
            text = scrollHint,
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(bottom = 4.dp),
        )
        Column(
            modifier = modifier
                .fillMaxWidth()
                .horizontalScroll(scrollState)
                .testTag("${cardTag}_scroll"),
        ) {
            content()
        }
    } else {
        Column(modifier = modifier.fillMaxWidth()) {
            content()
        }
    }
}

/**
 * The table's header row: `titleSmall`/`onSurfaceVariant` cells that wrap
 * naturally at words with no line cap, Start-aligned over the label column
 * and End-aligned over the figures.
 */
@Composable
private fun MonthReportHeaderRow(
    columns: List<MonthReportColumnSpec>,
    widthsPx: List<Int>,
    rowTag: String,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp)
            .testTag(rowTag),
        horizontalArrangement = Arrangement.spacedBy(MonthReportColumnGap),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        for (index in columns.indices) {
            val column = columns[index]
            Text(
                text = column.header,
                style = MaterialTheme.typography.titleSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = if (column.isLabel) TextAlign.Start else TextAlign.End,
                modifier = Modifier
                    .width(with(LocalDensity.current) { widthsPx[index].toDp() })
                    .testTag("${rowTag}_${column.id}"),
            )
        }
    }
}

/**
 * One data row: the full-width category label (Start, wraps at words) and
 * the figure cells (End, one line, no shrinking or ellipsis). Each figure
 * speaks the category, column heading and full amount through
 * `report_month_value_a11y`.
 */
@Composable
private fun MonthReportDataRow(
    row: MonthReportTableRow,
    columns: List<MonthReportColumnSpec>,
    widthsPx: List<Int>,
    rowTag: String,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp)
            .testTag(rowTag),
        horizontalArrangement = Arrangement.spacedBy(MonthReportColumnGap),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            text = row.label,
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurface,
            textAlign = TextAlign.Start,
            modifier = Modifier
                .width(with(LocalDensity.current) { widthsPx[0].toDp() })
                .testTag("${rowTag}_${columns[0].id}"),
        )
        for (index in row.values.indices) {
            val column = columns[index + 1]
            val spoken = stringResource(
                R.string.report_month_value_a11y,
                row.label,
                column.header,
                row.a11yAmounts.getOrElse(index) { row.values[index] },
            )
            Text(
                text = row.values[index],
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurface,
                textAlign = TextAlign.End,
                maxLines = 1,
                softWrap = false,
                overflow = TextOverflow.Clip,
                modifier = Modifier
                    .width(with(LocalDensity.current) { widthsPx[index + 1].toDp() })
                    .testTag("${rowTag}_${column.id}")
                    .semantics { contentDescription = spoken },
            )
        }
    }
}
