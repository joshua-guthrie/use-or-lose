package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.KeyboardArrowDown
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
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R

/**
 * The Reports tab's eight-row list (8B). The Leave year selector at the top
 * is the single year source; every year-scoped row opens its sub-screen with
 * the selected year captured as the route argument.
 */
@Composable
fun ReportsScreen(
    viewModel: ReportsViewModel,
    onOpenSummary: (Int) -> Unit,
    onOpenSeasonality: (Int) -> Unit,
    onOpenHeatmap: (Int) -> Unit,
    onOpenLifecycle: (Int) -> Unit,
    onOpenCumulative: (Int) -> Unit,
    onOpenBalance: (Int) -> Unit,
    onOpenMonthReport: () -> Unit,
    onOpenYearOverYear: () -> Unit,
) {
    val state by viewModel.state.collectAsState()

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
                    text = stringResource(R.string.reports_year_label, state.selectedYear ?: 0),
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
                        viewModel.selectYear(year)
                    },
                )
            }
        }
        val selectedYear = state.selectedYear
        ReportOpenRow(R.string.report_summary_open, "reports_summary") {
            selectedYear?.let(onOpenSummary)
        }
        ReportOpenRow(R.string.report_seasonality_open, "reports_seasonality") {
            selectedYear?.let(onOpenSeasonality)
        }
        ReportOpenRow(R.string.report_heatmap_open, "reports_heatmap") {
            selectedYear?.let(onOpenHeatmap)
        }
        ReportOpenRow(R.string.report_lifecycle_open, "reports_lifecycle") {
            selectedYear?.let(onOpenLifecycle)
        }
        ReportOpenRow(R.string.report_cumulative_open, "reports_cumulative") {
            selectedYear?.let(onOpenCumulative)
        }
        ReportOpenRow(R.string.report_balance_open, "reports_balance") {
            selectedYear?.let(onOpenBalance)
        }
        ReportOpenRow(R.string.report_yoy_open, "reports_yoy", onClick = onOpenYearOverYear)
        ReportOpenRow(R.string.report_month_report_open, "reports_month_report", onClick = onOpenMonthReport)
    }
}

@Composable
private fun ReportOpenRow(labelRes: Int, tag: String, onClick: () -> Unit) {
    Text(
        text = stringResource(labelRes),
        style = MaterialTheme.typography.titleMedium,
        color = MaterialTheme.colorScheme.primary,
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick)
            .padding(vertical = 8.dp)
            .testTag(tag),
    )
}

/** A label/value row shared by the report tables. */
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
