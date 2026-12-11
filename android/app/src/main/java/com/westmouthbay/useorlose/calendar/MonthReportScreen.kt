package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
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
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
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
            ReportBody(result)
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun ReportBody(result: MonthReportResult) {
    val context = LocalContext.current
    Text(
        text = context.getString(R.string.report_month_year, result.year, monthName(context, result.month)),
        style = MaterialTheme.typography.headlineMedium,
        modifier = Modifier.padding(vertical = 12.dp),
    )
    result.periods.forEachIndexed { index, period ->
        Surface(
            color = MaterialTheme.colorScheme.surfaceVariant,
            shape = RoundedCornerShape(12.dp),
            modifier = Modifier
                .fillMaxWidth()
                .padding(vertical = 8.dp)
                .testTag("month_report_period_${index + 1}"),
        ) {
            Column(modifier = Modifier.padding(16.dp)) {
                // The pay period of the year number (issue #58): the ledger's
                // pay_period_number, not the period's position inside this
                // month. Stores without a number fall back to that position.
                Text(
                    text = stringResource(R.string.share_period_heading, period.number ?: (index + 1)),
                    style = MaterialTheme.typography.titleMedium,
                )
                ReportRow(
                    context,
                    stringResource(R.string.report_month_span, formatDay(period.start), formatDay(period.end)),
                    stringResource(R.string.report_month_payday, period.payday?.let(::formatDay) ?: "—"),
                )
                for (category in period.close.keys.sorted()) {
                    PeriodCategoryRow(
                        label = BalancePresentation.fullLabel(context, category),
                        totals = context.getString(
                            R.string.report_month_period_totals,
                            BalancePresentation.formatHours(period.earned[category] ?: 0.0),
                            BalancePresentation.formatHours(period.used[category] ?: 0.0),
                            BalancePresentation.formatHours(period.close[category] ?: 0.0),
                        ),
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
        Column(modifier = Modifier.padding(16.dp)) {
            Text(
                text = stringResource(R.string.report_month_today),
                style = MaterialTheme.typography.titleMedium,
            )
            for (category in result.today.keys.sorted()) {
                ReportRow(
                    context,
                    BalancePresentation.fullLabel(context, category),
                    BalancePresentation.formatHours(result.today[category] ?: 0.0) + " h",
                )
            }
        }
    }
}

private fun monthName(context: android.content.Context, month: Int): String =
    java.time.Month.of(month).getDisplayName(java.time.format.TextStyle.FULL, java.util.Locale.getDefault())

/**
 * One leave category inside a period card: the full category label on its
 * own line, with the earned/used/close totals beneath it. The shared
 * label/value row cannot fit the long totals string on a portrait screen:
 * the unweighted value claims its whole width, the weighted label falls to
 * zero and stacks one letter per line under the metrics text (issue #32).
 * Stacking the two lines keeps the label horizontal and the figures clear
 * at any portrait width; each line wraps at word boundaries when needed.
 */
@Composable
private fun PeriodCategoryRow(label: String, totals: String) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 2.dp),
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.bodyLarge,
        )
        Text(
            text = totals,
            style = MaterialTheme.typography.bodyLarge,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

private val DAY_FORMAT = java.time.format.DateTimeFormatter.ofPattern("MMM d", java.util.Locale.getDefault())

private fun formatDay(day: java.time.LocalDate): String = day.format(DAY_FORMAT)
