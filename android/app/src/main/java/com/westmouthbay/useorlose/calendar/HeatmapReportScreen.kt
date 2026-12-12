package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.DropdownMenuItem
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
 * 8B Calendar heatmap (`T-REP-HEAT-01`): the year and used-hours filter
 * over the shared heatmap result.
 *
 * Issue #108: the report shows only the monthly-calendar grid (the #85
 * design). The old flat year strip, the summary table and the caption are
 * gone; the year and category chips stay (the year chip picks the leave
 * year the grid renders, starting from the Reports-list selection). Tapping
 * the grid opens the #101 pinch-zoom viewer.
 */
@Composable
fun HeatmapReportScreen(
    viewModel: ReportChartViewModel,
    year: Int,
    onBack: () -> Unit,
    today: LocalDate,
) {
    val state by viewModel.state.collectAsState()
    var selectedYear by rememberSaveable { mutableStateOf(year) }
    var filterKey by rememberSaveable { mutableStateOf("all-used") }

    LaunchedEffect(Unit) {
        viewModel.loadYears()
    }

    LaunchedEffect(selectedYear, filterKey) {
        val request = JSONObject()
            .put("family", "heatmap")
            .put("year", selectedYear)
            .put("view", "monthly")
            .put("filter_key", filterKey)
            .put("profile", "analytics-1610")
        viewModel.begin("heatmap", selectedYear, request, today)
    }

    ReportChartScreen(
        title = "Calendar heatmap",
        state = state,
        onBack = onBack,
        onShare = viewModel::sharePng,
        onShareIntentLaunched = viewModel::consumeShareIntent,
        selector = {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(vertical = 4.dp)) {
                SelectorDropdown(
                    label = selectedYear.toString(),
                    tag = "heatmap_year",
                ) { close ->
                    state.years.forEach { candidate ->
                        DropdownMenuItem(
                            text = { Text(candidate.toString()) },
                            onClick = { close(); selectedYear = candidate },
                        )
                    }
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
        // Issue #108: no summary table or caption below the single graphic.
        table = {},
        // Issue #108: the tall monthly grid lives in the scrollable panel so
        // the title and the legend are never cropped by the fixed slot.
        chartScrollable = true,
        // Issue #109: tapping the grid starts the hi-res zoom render.
        onZoomRequest = viewModel::beginZoom,
    )
}
