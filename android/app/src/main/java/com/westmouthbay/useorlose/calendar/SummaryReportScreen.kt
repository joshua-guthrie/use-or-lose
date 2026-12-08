package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.core.ReportsResult

/**
 * 8B Summary (`T-REP-SUM-01`). Data source note: until the planner lands the
 * typed Summary adapter (admission brief Q4), this screen reads the I13
 * `read_api.reports` result; the adapter swaps the source without changing
 * this layout.
 */
@Composable
fun SummaryReportScreen(
    viewModel: ReportsViewModel,
    onBack: () -> Unit,
) {
    val state by viewModel.state.collectAsState()
    val context = LocalContext.current

    Column(modifier = Modifier.fillMaxSize()) {
        Row {
            IconButton(onClick = onBack, modifier = Modifier.padding(4.dp)) {
                Icon(
                    Icons.AutoMirrored.Filled.ArrowBack,
                    contentDescription = stringResource(R.string.back),
                )
            }
            Text(
                text = stringResource(R.string.report_summary_open),
                style = MaterialTheme.typography.titleLarge,
                modifier = Modifier.padding(top = 14.dp),
            )
        }
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp),
        ) {
            val result = state.result
            if (result == null) {
                Text(
                    text = state.error?.message ?: stringResource(R.string.unavailable),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(vertical = 12.dp),
                )
                return@Column
            }
            Surface(
                color = MaterialTheme.colorScheme.surfaceVariant,
                shape = MaterialTheme.shapes.medium,
                modifier = Modifier
                    .fillMaxSize()
                    .padding(vertical = 8.dp),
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
                        "summary_absence",
                    )
                    ReportRow(
                        context,
                        context.getString(R.string.reports_overtime),
                        BalancePresentation.formatHours(result.totals.overtimeHours) + " h",
                        "summary_overtime",
                    )
                    ReportRow(
                        context,
                        context.getString(R.string.reports_credit),
                        BalancePresentation.formatHours(result.totals.creditHours) + " h",
                        "summary_credit",
                    )
                }
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}
