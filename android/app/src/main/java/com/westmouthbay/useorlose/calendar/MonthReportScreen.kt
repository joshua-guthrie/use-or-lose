package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Share
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.core.MonthReportResult

/**
 * The on-screen Month report (I15, T-REP-MONTH-01): the pay periods with
 * earned/used/close and Today's balances, plus the PDF/PNG Sharesheet
 * handoff (T-REP-SHARE-01). A failed render offers Retry.
 */
@Composable
fun MonthReportScreen(
    viewModel: MonthReportViewModel,
    onBack: () -> Unit,
) {
    val state by viewModel.state.collectAsState()
    val context = LocalContext.current
    var shareMenu by remember { mutableStateOf(false) }

    val shareIntent = state.shareIntent
    LaunchedEffect(shareIntent) {
        if (shareIntent != null) {
            context.startActivity(shareIntent)
            viewModel.consumeShareIntent()
        }
    }

    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(56.dp)
                .padding(horizontal = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconButton(onClick = onBack, modifier = Modifier.testTag("month_report_back")) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = stringResource(R.string.back))
            }
            Text(
                text = stringResource(R.string.report_month_title),
                style = MaterialTheme.typography.titleLarge,
                modifier = Modifier.weight(1f),
            )
            if (state.result != null && !state.loading) {
                Box {
                    IconButton(
                        onClick = { shareMenu = true },
                        modifier = Modifier.testTag("month_report_share"),
                    ) {
                        Icon(Icons.Filled.Share, contentDescription = stringResource(R.string.share_action))
                    }
                    DropdownMenu(expanded = shareMenu, onDismissRequest = { shareMenu = false }) {
                        DropdownMenuItem(
                            text = { Text(stringResource(R.string.share_as_pdf)) },
                            onClick = {
                                shareMenu = false
                                viewModel.share(MonthReportViewModel.ShareFormat.PDF)
                            },
                        )
                        DropdownMenuItem(
                            text = { Text(stringResource(R.string.share_as_png)) },
                            onClick = {
                                shareMenu = false
                                viewModel.share(MonthReportViewModel.ShareFormat.PNG)
                            },
                        )
                    }
                }
            }
        }
        if (state.shareError) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier.padding(horizontal = 16.dp),
            ) {
                Text(
                    text = stringResource(R.string.share_retry),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.error,
                    modifier = Modifier.weight(1f).testTag("share_retry"),
                )
            }
        }
        Column(
            modifier = Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp),
        ) {
            val months = state.months
            if (months.isNotEmpty()) {
                var monthMenu by remember { mutableStateOf(false) }
                Surface(
                    color = MaterialTheme.colorScheme.surfaceVariant,
                    shape = RoundedCornerShape(8.dp),
                    modifier = Modifier
                        .padding(vertical = 4.dp)
                        .clickable { monthMenu = true }
                        .testTag("month_report_month"),
                ) {
                    Text(
                        text = monthName(context, state.result?.month ?: months.first()),
                        style = MaterialTheme.typography.bodyLarge,
                        modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp),
                    )
                }
                DropdownMenu(expanded = monthMenu, onDismissRequest = { monthMenu = false }) {
                    months.forEach { month ->
                        DropdownMenuItem(
                            text = { Text(monthName(context, month)) },
                            onClick = {
                                monthMenu = false
                                val year = state.result?.year ?: return@DropdownMenuItem
                                viewModel.selectMonth(year, month, state.today ?: java.time.LocalDate.now())
                            },
                        )
                    }
                }
            }
            val result = state.result
            if (result == null) {
                if (state.loading) {
                    CircularProgressIndicator(modifier = Modifier.padding(vertical = 12.dp).height(20.dp))
                } else {
                    Text(
                        text = state.error?.message ?: stringResource(R.string.unavailable),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(vertical = 12.dp),
                    )
                }
                Spacer(Modifier.height(24.dp))
                return@Column
            }
            MonthReportBody(result)
            Spacer(Modifier.height(24.dp))
        }
    }
}

/**
 * The Month report result area (I145): one bespoke table per pay-period
 * card (Leave Type | Earned | Used | At Close) and a two-column Today card
 * (Leave Type | Balance). The period span and payday stay on their own
 * full-width metadata lines above the grid, and Today keeps its existing
 * `hours_value` " h" suffix. Widths resolve once for all period grids of
 * the displayed month (so every period lines up at the same scroll
 * position) and independently for Today; when the resolved columns cannot
 * fit the card, the grid pans horizontally under its scroll hint.
 */
@Composable
internal fun MonthReportBody(result: MonthReportResult) {
    val context = LocalContext.current
    val headerStyle = MaterialTheme.typography.titleSmall
    val valueStyle = MaterialTheme.typography.bodyMedium
    val textMeasurer = rememberTextMeasurer()
    val periodRows = remember(result) {
        result.periods.map { period ->
            period.close.keys.sorted().map { category ->
                MonthReportTableRow(
                    categoryKey = category,
                    label = BalancePresentation.fullLabel(context, category),
                    values = listOf(
                        BalancePresentation.formatHours(period.earned[category] ?: 0.0),
                        BalancePresentation.formatHours(period.used[category] ?: 0.0),
                        BalancePresentation.formatHours(period.close[category] ?: 0.0),
                    ),
                )
            }
        }
    }
    val todayRows = remember(result) {
        result.today.keys.sorted().map { category ->
            val amount = BalancePresentation.formatHours(result.today[category] ?: 0.0)
            MonthReportTableRow(
                categoryKey = category,
                label = BalancePresentation.fullLabel(context, category),
                values = listOf(context.getString(R.string.hours_value, amount)),
                a11yAmounts = listOf(amount),
            )
        }
    }
    BoxWithConstraints(modifier = Modifier.fillMaxWidth()) {
        val density = LocalDensity.current
        // Each card pads 12 dp on both sides; the grids resolve against the
        // bounded card content width, not the raw card or screen width.
        val cardContentPx = with(density) { (maxWidth - 24.dp).roundToPx() }
        val periodColumns = remember(periodRows) {
            val flat = periodRows.flatten()
            listOf(
                MonthReportColumnSpec(
                    id = "leave_type",
                    header = context.getString(R.string.report_month_col_leave_type),
                    isLabel = true,
                    values = flat.map { it.label },
                ),
                MonthReportColumnSpec(
                    id = "earned",
                    header = context.getString(R.string.report_month_col_earned),
                    isLabel = false,
                    values = flat.map { it.values[0] },
                ),
                MonthReportColumnSpec(
                    id = "used",
                    header = context.getString(R.string.report_month_col_used),
                    isLabel = false,
                    values = flat.map { it.values[1] },
                ),
                MonthReportColumnSpec(
                    id = "at_close",
                    header = context.getString(R.string.report_month_col_at_close),
                    isLabel = false,
                    values = flat.map { it.values[2] },
                ),
            )
        }
        val todayColumns = remember(todayRows) {
            listOf(
                MonthReportColumnSpec(
                    id = "leave_type",
                    header = context.getString(R.string.report_month_col_leave_type),
                    isLabel = true,
                    values = todayRows.map { it.label },
                ),
                MonthReportColumnSpec(
                    id = "balance",
                    header = context.getString(R.string.report_month_col_balance),
                    isLabel = false,
                    values = todayRows.map { it.values[0] },
                ),
            )
        }
        val periodWidths = remember(
            periodColumns, cardContentPx, density, headerStyle, valueStyle, textMeasurer,
        ) {
            resolveMonthReportColumnWidths(
                columns = periodColumns,
                floorsDp = MonthReportPeriodColumnFloorsDp,
                spareWeights = MonthReportPeriodSpareWeights,
                contentPx = cardContentPx,
                density = density,
                headerStyle = headerStyle,
                valueStyle = valueStyle,
                textMeasurer = textMeasurer,
            )
        }
        val todayWidths = remember(
            todayColumns, cardContentPx, density, headerStyle, valueStyle, textMeasurer,
        ) {
            resolveMonthReportColumnWidths(
                columns = todayColumns,
                floorsDp = MonthReportTodayColumnFloorsDp,
                spareWeights = MonthReportTodaySpareWeights,
                contentPx = cardContentPx,
                density = density,
                headerStyle = headerStyle,
                valueStyle = valueStyle,
                textMeasurer = textMeasurer,
            )
        }
        val scrollHint = stringResource(R.string.report_month_scroll_columns)
        // A newly selected month starts every grid at its logical Start:
        // the scroll states and card composition reset when the year/month
        // changes (one card's pan never moves another).
        key(result.year, result.month) {
            Column {
                Text(
                    text = context.getString(
                        R.string.report_month_year,
                        result.year,
                        monthName(context, result.month),
                    ),
                    style = MaterialTheme.typography.headlineMedium,
                    modifier = Modifier.padding(vertical = 12.dp),
                )
                result.periods.forEachIndexed { index, period ->
                    val cardTag = "month_report_period_${index + 1}"
                    Surface(
                        color = MaterialTheme.colorScheme.surfaceVariant,
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(vertical = 8.dp)
                            .testTag(cardTag),
                    ) {
                        Column(modifier = Modifier.padding(horizontal = 12.dp, vertical = 12.dp)) {
                            // The pay period of the year number (issue #58): the
                            // ledger's pay_period_number, not the position inside
                            // this month. Stores without a number fall back to it.
                            Text(
                                text = stringResource(
                                    R.string.share_period_heading,
                                    period.number ?: (index + 1),
                                ),
                                style = MaterialTheme.typography.titleMedium,
                                modifier = Modifier.semantics { heading() },
                            )
                            Text(
                                text = stringResource(
                                    R.string.report_month_span,
                                    formatDay(period.start),
                                    formatDay(period.end),
                                ),
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                            Spacer(Modifier.height(2.dp))
                            Text(
                                text = stringResource(
                                    R.string.report_month_payday,
                                    period.payday?.let(::formatDay) ?: "\u2014",
                                ),
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                            if (periodRows[index].isNotEmpty()) {
                                Spacer(Modifier.height(10.dp))
                                MonthReportTable(
                                    columns = periodColumns,
                                    rows = periodRows[index],
                                    widthsPx = periodWidths,
                                    contentPx = cardContentPx,
                                    cardTag = cardTag,
                                    scrollHint = scrollHint,
                                )
                            }
                        }
                    }
                }
                Surface(
                    color = MaterialTheme.colorScheme.surfaceVariant,
                    shape = RoundedCornerShape(12.dp),
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(vertical = 8.dp)
                        .testTag("month_report_today"),
                ) {
                    Column(modifier = Modifier.padding(horizontal = 12.dp, vertical = 12.dp)) {
                        Text(
                            text = stringResource(R.string.report_month_today),
                            style = MaterialTheme.typography.titleMedium,
                            modifier = Modifier.semantics { heading() },
                        )
                        if (todayRows.isNotEmpty()) {
                            MonthReportTable(
                                columns = todayColumns,
                                rows = todayRows,
                                widthsPx = todayWidths,
                                contentPx = cardContentPx,
                                cardTag = "month_report_today",
                                scrollHint = scrollHint,
                            )
                        }
                    }
                }
            }
        }
    }
}

private fun monthName(context: android.content.Context, month: Int): String =
    java.time.Month.of(month).getDisplayName(java.time.format.TextStyle.FULL, java.util.Locale.getDefault())

private val DAY_FORMAT = java.time.format.DateTimeFormatter.ofPattern("MMM d", java.util.Locale.getDefault())

private fun formatDay(day: java.time.LocalDate): String = day.format(DAY_FORMAT)
