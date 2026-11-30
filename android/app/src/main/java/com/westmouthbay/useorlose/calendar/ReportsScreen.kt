package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.clickable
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
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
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
import com.westmouthbay.useorlose.core.ReportsResult
import java.time.LocalDate

/**
 * The Reports tab's first families (I13): the year summary, the monthly
 * usage series and the per-day heatmap inputs, from the shared reports
 * read. Read-only.
 */
@Composable
fun ReportsScreen(
    viewModel: ReportsViewModel,
    onOpenMonthReport: () -> Unit,
    onOpenYearOverYear: () -> Unit,
) {
    val state by viewModel.state.collectAsState()
    val context = LocalContext.current

    Column(modifier = Modifier.fillMaxSize()) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp),
        ) {
            Text(
                text = stringResource(R.string.reports_title),
                style = MaterialTheme.typography.headlineMedium,
                modifier = Modifier.padding(top = 12.dp),
            )
            var yearMenu by remember { mutableStateOf(false) }
            Surface(
                color = MaterialTheme.colorScheme.surfaceVariant,
                shape = RoundedCornerShape(8.dp),
                modifier = Modifier
                    .padding(vertical = 4.dp)
                    .clickable { yearMenu = true }
                    .testTag("reports_year"),
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp),
                ) {
                    Text(
                        text = stringResource(R.string.reports_year_label, state.result?.year ?: 0),
                        style = MaterialTheme.typography.bodyLarge,
                        modifier = Modifier.weight(1f),
                    )
                    Icon(Icons.Filled.KeyboardArrowDown, contentDescription = null)
                }
            }
            DropdownMenu(expanded = yearMenu, onDismissRequest = { yearMenu = false }) {
                state.years.forEach { year ->
                    DropdownMenuItem(
                        text = { Text(year.toString()) },
                        onClick = {
                            yearMenu = false
                            val today = java.time.LocalDate.now()
                            viewModel.selectYear(year, today)
                        },
                    )
                }
            }
            Text(
                text = stringResource(R.string.report_month_open),
                style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.primary,
                modifier = Modifier
                    .fillMaxWidth()
                    .clickable(onClick = onOpenMonthReport)
                    .padding(vertical = 8.dp)
                    .testTag("reports_month_report"),
            )
            Text(
                text = stringResource(R.string.report_yoy_open),
                style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.primary,
                modifier = Modifier
                    .fillMaxWidth()
                    .clickable(onClick = onOpenYearOverYear)
                    .padding(vertical = 8.dp)
                    .testTag("reports_yoy"),
            )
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
            SummaryCard(result, context)
            MonthlyCard(result, context)
            HeatmapCard(result, context)
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun SummaryCard(result: ReportsResult, context: android.content.Context) {
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 8.dp)
            .testTag("reports_summary"),
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Text(
                text = context.getString(R.string.reports_summary_title, result.year),
                style = MaterialTheme.typography.titleMedium,
            )
            Spacer(Modifier.height(4.dp))
            ReportRow(
                context,
                context.getString(R.string.reports_absence),
                BalancePresentation.formatHours(result.totals.physicalAbsenceHours) + " h",
            )
            ReportRow(
                context,
                context.getString(R.string.reports_overtime),
                BalancePresentation.formatHours(result.totals.overtimeHours) + " h",
            )
            ReportRow(
                context,
                context.getString(R.string.reports_credit),
                BalancePresentation.formatHours(result.totals.creditHours) + " h",
            )
        }
    }
}

@Composable
private fun MonthlyCard(result: ReportsResult, context: android.content.Context) {
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 8.dp)
            .testTag("reports_months"),
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Text(
                text = stringResource(R.string.reports_months_title),
                style = MaterialTheme.typography.titleMedium,
            )
            result.months.forEach { (month, usage) ->
                ReportRow(
                    context,
                    month,
                    BalancePresentation.formatHours(usage.used) + " h",
                )
            }
        }
    }
}

@Composable
private fun HeatmapCard(result: ReportsResult, context: android.content.Context) {
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 8.dp)
            .testTag("reports_heatmap"),
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Text(
                text = stringResource(R.string.reports_heatmap_title),
                style = MaterialTheme.typography.titleMedium,
            )
            Spacer(Modifier.height(4.dp))
            Text(
                text = context.getString(
                    R.string.reports_heatmap_days,
                    result.days.count { it.value.used > 0.0 },
                ),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

@Composable
fun ReportRow(
    context: android.content.Context,
    label: String,
    value: String,
    testTag: String? = null,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 2.dp)
            .then(if (testTag != null) Modifier.testTag(testTag) else Modifier),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.bodyLarge,
            modifier = Modifier.weight(1f),
        )
        Text(
            text = value,
            style = MaterialTheme.typography.bodyLarge,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}
