package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.DropdownMenuItem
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

private val HEATMAP_FILTERS = listOf(
    "all-used" to "All leave used",
    "annual:used" to "Annual used",
    "sick:used" to "Sick used",
    "comp:used" to "Comp used",
    "credit:used" to "Credit used",
)

/**
 * 8B Calendar heatmap (`T-REP-HEAT-01`): year/month view toggle and the
 * used-hours filter over the shared heatmap result.
 */
@Composable
fun HeatmapReportScreen(
    viewModel: ReportChartViewModel,
    year: Int,
    onBack: () -> Unit,
    today: LocalDate,
) {
    val state by viewModel.state.collectAsState()
    var view by rememberSaveable { mutableStateOf("year") }
    var filterKey by rememberSaveable { mutableStateOf("all-used") }

    LaunchedEffect(year, view, filterKey) {
        val request = JSONObject()
            .put("family", "heatmap")
            .put("year", year)
            .put("view", view)
            .put("filter_key", filterKey)
            .put("profile", "analytics-1610")
        viewModel.begin("heatmap", year, request, today)
    }

    ReportChartScreen(
        title = "Calendar heatmap",
        state = state,
        onBack = onBack,
        onShare = viewModel::sharePng,
        onShareIntentLaunched = viewModel::consumeShareIntent,
        onRegionTapped = viewModel::onRegionTapped,
        onDismissEntries = viewModel::dismissEntries,
        selector = {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(vertical = 4.dp)) {
                SelectorDropdown(label = if (view == "year") "Year" else "Month", tag = "heatmap_view") { close ->
                    DropdownMenuItem(text = { Text("Year") }, onClick = { close(); view = "year" })
                    DropdownMenuItem(text = { Text("Month") }, onClick = { close(); view = "month" })
                }
                SelectorDropdown(
                    label = HEATMAP_FILTERS.first { it.first == filterKey }.second,
                    tag = "heatmap_filter",
                ) { close ->
                    HEATMAP_FILTERS.forEach { (key, name) ->
                        DropdownMenuItem(text = { Text(name) }, onClick = { close(); filterKey = key })
                    }
                }
            }
        },
        table = { result -> HeatmapTable(result) },
    )
}

@Composable
private fun HeatmapTable(result: JSONObject) {
    Text(
        text = result.getString("title"),
        style = MaterialTheme.typography.titleMedium,
        modifier = Modifier.padding(top = 8.dp, bottom = 4.dp),
    )
    val rows = result.getJSONArray("rows")
    val active = (0 until rows.length()).count { rows.getJSONObject(it).getDouble("full_day_total") > 0.0 }
    ReportTable(
        headers = emptyList(),
        rows = listOf(
            listOf("Dated cells", "${rows.length()} (${active} with activity)"),
            listOf("Maximum cell", BalancePresentation.formatHours(result.getDouble("maximum")) + " h"),
        ),
        labelSizedToContent = true,
        rowTestTags = listOf("heatmap_cell_count", "heatmap_maximum"),
    )
}
