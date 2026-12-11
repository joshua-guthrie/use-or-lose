package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import org.json.JSONObject
import java.time.LocalDate

/** The absence categories selectable for the cumulative curve. */
private val CUMULATIVE_CATEGORIES = listOf(
    "annual" to "Annual",
    "sick" to "Sick",
    "comp" to "Comp",
    "credit" to "Credit",
    "travel_comp" to "Travel Comp",
    "time_off_award" to "Time-Off Award",
    "ppl" to "PPL",
)

/**
 * 8B Cumulative usage (`T-REP-CUM-01`): the absence-only distinct multi-select
 * over the shared cumulative result with its exact summary table.
 */
@Composable
fun CumulativeReportScreen(
    viewModel: ReportChartViewModel,
    year: Int,
    onBack: () -> Unit,
    today: LocalDate,
) {
    val state by viewModel.state.collectAsState()
    var selected by rememberSaveable { mutableStateOf(setOf("annual")) }

    LaunchedEffect(year, selected) {
        val request = JSONObject()
            .put("family", "cumulative")
            .put("year", year)
            .put("profile", "analytics-1610")
        val array = org.json.JSONArray()
        selected.toList().sorted().forEach(array::put)
        request.put("categories", array)
        viewModel.begin("cumulative", year, request, today)
    }

    ReportChartScreen(
        title = "Cumulative usage",
        state = state,
        onBack = onBack,
        onShare = viewModel::sharePng,
        onShareIntentLaunched = viewModel::consumeShareIntent,
        onRegionTapped = viewModel::onRegionTapped,
        onDismissEntries = viewModel::dismissEntries,
        selector = {
            Row(
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                modifier = Modifier
                    .padding(vertical = 4.dp)
                    .horizontalScroll(rememberScrollState()),
            ) {
                CUMULATIVE_CATEGORIES.forEach { (key, name) ->
                    FilterChip(
                        selected = key in selected,
                        onClick = {
                            selected = if (key in selected && selected.size > 1) {
                                selected - key
                            } else if (key in selected) {
                                selected
                            } else {
                                selected + key
                            }
                        },
                        label = { Text(name) },
                    )
                }
            }
        },
        table = { result -> CumulativeTable(result) },
    )
}

@Composable
private fun CumulativeTable(result: JSONObject) {
    Text(
        text = result.getString("title"),
        style = MaterialTheme.typography.titleMedium,
        modifier = Modifier.padding(top = 8.dp, bottom = 4.dp),
    )
    val summary = result.getJSONObject("summary")
    val points = result.getJSONArray("points")
    val last = points.getJSONObject(points.length() - 1)
    ReportTable(
        headers = emptyList(),
        rows = listOf(
            listOf("Total hours", BalancePresentation.formatHours(summary.getDouble("total_hours")) + " h"),
            listOf("Transactions", summary.getInt("transaction_count").toString()),
            listOf("Range", "${summary.getString("start")} \u2013 ${summary.getString("end")}"),
            listOf(
                "Final point",
                "${last.getString("date")} \u00b7 ${BalancePresentation.formatHours(last.getDouble("hours"))} h",
            ),
        ),
        labelSizedToContent = true,
        rowTestTags = listOf("cumulative_total", "cumulative_count", "cumulative_range", "cumulative_final"),
    )
}
