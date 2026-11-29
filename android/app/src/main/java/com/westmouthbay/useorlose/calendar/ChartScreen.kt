package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.Canvas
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
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.core.BalanceSeriesResult
import com.westmouthbay.useorlose.core.CumulativeUsageResult

/**
 * The time-series charts (I14): the balance-over-time chart with period-end
 * labels, and the cumulative-usage chart with the exact contributor rows.
 * Read-only; the series data comes from the shared facade.
 */
@Composable
fun ChartScreen(
    viewModel: ChartViewModel,
) {
    val state by viewModel.state.collectAsState()
    val context = LocalContext.current

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp),
    ) {
        Text(
            text = stringResource(R.string.chart_title),
            style = MaterialTheme.typography.headlineMedium,
            modifier = Modifier.padding(vertical = 12.dp),
        )
        val balance = state.balance
        if (balance == null) {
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
        } else {
            BalanceChart(balance, context)
        }
        val cumulative = state.cumulative
        if (cumulative != null && cumulative.points.isNotEmpty()) {
            CumulativeChart(cumulative, context)
        }
        Spacer(Modifier.height(24.dp))
    }
}

@Composable
private fun BalanceChart(result: BalanceSeriesResult, context: android.content.Context) {
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 8.dp)
            .testTag("chart_balance"),
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Text(
                text = context.getString(
                    R.string.chart_balance_title,
                    BalancePresentation.fullLabel(context, result.category),
                    result.year,
                ),
                style = MaterialTheme.typography.titleMedium,
            )
            Spacer(Modifier.height(8.dp))
            val maximum = (result.points.maxOfOrNull { it.hours } ?: 0.0).coerceAtLeast(1.0)
            val barColor = MaterialTheme.colorScheme.primary
            Canvas(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(140.dp),
            ) {
                val step = size.width / result.points.size.coerceAtLeast(1)
                result.points.forEachIndexed { index, point ->
                    val barHeight = (point.hours / maximum).toFloat() * size.height
                    drawRect(
                        color = barColor,
                        topLeft = Offset(index * step + 2f, size.height - barHeight),
                        size = Size(step - 4f, barHeight),
                    )
                }
            }
            Text(
                text = result.points.lastOrNull()?.let { point ->
                    context.getString(
                        R.string.chart_balance_last,
                        point.date.toString(),
                        BalancePresentation.formatHours(point.hours),
                    )
                } ?: context.getString(R.string.chart_no_data),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

@Composable
private fun CumulativeChart(result: CumulativeUsageResult, context: android.content.Context) {
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 8.dp)
            .testTag("chart_cumulative"),
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Text(
                text = context.getString(R.string.chart_cumulative_title, result.year),
                style = MaterialTheme.typography.titleMedium,
            )
            Spacer(Modifier.height(8.dp))
            result.points.forEach { point ->
                Row(
                    modifier = Modifier.fillMaxWidth().padding(vertical = 2.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = point.date.toString(),
                        style = MaterialTheme.typography.bodyMedium,
                        modifier = Modifier.weight(1f),
                    )
                    Text(
                        text = BalancePresentation.formatHours(point.hours) + " h",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
    }
}
