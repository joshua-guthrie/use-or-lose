package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import org.json.JSONObject
import java.time.LocalDate

/** The six approved balance series (companion categories). */
val BALANCE_SERIES = listOf("annual", "sick", "credit", "comp", "travel_comp", "time_off_award")

private fun categoryName(category: String): String = when (category) {
    "annual" -> "Annual Leave"
    "sick" -> "Sick Leave"
    "credit" -> "Credit Hours"
    "comp" -> "Comp Time"
    "travel_comp" -> "Travel Comp"
    else -> "Time-Off Award"
}

// Column headers for the balance period-end table (issue #82). Hardcoded
// pending string resources the coordinator adds at wrap-up:
//   report_balance_column_period_end = "Period end"
//   report_balance_column_balance    = "Balance"
private const val PERIOD_END_HEADER = "Period end"
private const val BALANCE_HEADER = "Balance"

/**
 * 8B Balance charts (`T-REP-CHART-01`): the fixed per-category y-axis series
 * from the shared balance result, the shared renderer's PNG, and the exact
 * period-end table.
 */
@Composable
fun BalanceReportScreen(
    viewModel: ReportChartViewModel,
    year: Int,
    onBack: () -> Unit,
    today: LocalDate,
) {
    val state by viewModel.state.collectAsState()
    var category by rememberSaveable { mutableStateOf("annual") }

    LaunchedEffect(year, category) {
        val request = JSONObject()
            .put("family", "balance")
            .put("year", year)
            .put("category", category)
            .put("profile", "balance-1610")
        viewModel.begin("balance", year, request, today)
    }

    ReportChartScreen(
        title = categoryName(category),
        state = state,
        onBack = onBack,
        onShare = viewModel::sharePng,
        onShareIntentLaunched = viewModel::consumeShareIntent,
        onRegionTapped = viewModel::onRegionTapped,
        onDismissEntries = viewModel::dismissEntries,
        selector = {
            var menu by remember { mutableStateOf(false) }
            Surface(
                color = MaterialTheme.colorScheme.surfaceVariant,
                shape = MaterialTheme.shapes.medium,
                modifier = Modifier
                    .padding(vertical = 4.dp)
                    .clickable { menu = true }
                    .testTag("balance_category"),
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp),
                ) {
                    Text(
                        text = categoryName(category),
                        style = MaterialTheme.typography.bodyLarge,
                        modifier = Modifier.weight(1f),
                    )
                }
            }
            DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                BALANCE_SERIES.forEach { series ->
                    DropdownMenuItem(
                        text = { Text(categoryName(series)) },
                        onClick = {
                            menu = false
                            category = series
                        },
                    )
                }
            }
        },
        table = { result -> BalanceTable(result) },
    )
}

@Composable
private fun BalanceTable(result: JSONObject) {
    Text(
        text = "${result.getString("title")} \u00b7 ${result.getInt("year")}",
        style = MaterialTheme.typography.titleMedium,
        modifier = Modifier.padding(top = 8.dp, bottom = 4.dp),
    )
    val points = result.getJSONArray("points")
    val rows = (0 until points.length()).map { index ->
        val point = points.getJSONArray(index)
        listOf(point.getString(0), point.getString(1) + " h")
    }
    ReportTable(
        headers = listOf(PERIOD_END_HEADER, BALANCE_HEADER),
        rows = rows,
    )
}
