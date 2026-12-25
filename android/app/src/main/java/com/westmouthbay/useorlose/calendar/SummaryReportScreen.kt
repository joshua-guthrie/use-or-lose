package com.westmouthbay.useorlose.calendar

import android.content.Context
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
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.core.SummaryRow

/**
 * 8B Summary (`T-REP-SUM-01`), CORE-001: the headline is "Leave taken
 * through today", computed once by the shared `read_api.summary_rows`
 * contract the desktop Analytics uses too. Every row shows the shared
 * label, the D4-rounded hours, and the shared basis text with its
 * inclusive dates, so the phone and the desktop answer the same question
 * with the same words. A response without Summary rows (an older core)
 * shows Unavailable — never a derived fallback with different semantics.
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
                    val rows = result.summaryRows
                    if (rows.isEmpty()) {
                        Text(
                            text = stringResource(R.string.unavailable),
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.testTag("summary_unavailable"),
                        )
                    } else {
                        rows.forEach { row ->
                            SummaryMetricRow(context, row)
                        }
                    }
                }
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

/** One labeled Summary row: the shared label, D4 hours, and basis text. */
@Composable
private fun SummaryMetricRow(context: Context, row: SummaryRow) {
    ReportRow(
        context,
        row.label,
        BalancePresentation.formatHours(row.hours) + " h",
        "summary_${row.key}",
    )
    Text(
        text = summaryBasisText(context, row),
        style = MaterialTheme.typography.bodySmall,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier
            .padding(start = 4.dp, end = 4.dp, bottom = 8.dp)
            .testTag("summary_${row.key}_basis"),
    )
}

/** The inclusive basis dates plus the shared plain-text basis. */
private fun summaryBasisText(context: Context, row: SummaryRow): String {
    val start = row.startDate
    val end = row.endDate
    return if (start != null && end != null) {
        context.getString(R.string.summary_basis_range, start.toString(), end.toString(), row.basis)
    } else {
        row.basis
    }
}
