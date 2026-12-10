package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.dp
import org.json.JSONObject
import java.time.LocalDate

private val GROUPINGS = listOf("month" to "Month", "weekday" to "Weekday", "pay_period" to "Pay period")
private val ACTIVITIES = listOf("used" to "Used", "earned" to "Earned")
private val SEASONALITY_CATEGORIES = listOf(
    null to "All leave",
    "annual" to "Annual",
    "sick" to "Sick",
    "comp" to "Comp",
    "credit" to "Credit",
    "travel_comp" to "Travel Comp",
    "time_off_award" to "Time-Off Award",
    "ppl" to "PPL",
    "fmla" to "FMLA",
)

/**
 * 8B Seasonality (`T-REP-SEA-01`): grouping / category / activity selectors
 * over the shared seasonality result with its exact rows table.
 */
@Composable
fun SeasonalityReportScreen(
    viewModel: ReportChartViewModel,
    year: Int,
    onBack: () -> Unit,
    today: LocalDate,
) {
    val state by viewModel.state.collectAsState()
    var grouping by rememberSaveable { mutableStateOf("month") }
    var category by rememberSaveable { mutableStateOf<String?>(null) }
    var activity by rememberSaveable { mutableStateOf("used") }

    LaunchedEffect(year, grouping, category, activity) {
        val request = JSONObject()
            .put("family", "seasonality")
            .put("year", year)
            .put("grouping", grouping)
            .put("activity", activity)
            .put("profile", "analytics-1610")
        if (category != null) {
            request.put("category", category)
        }
        viewModel.begin("seasonality", year, request, today)
    }

    ReportChartScreen(
        title = "Seasonality",
        state = state,
        onBack = onBack,
        onShare = viewModel::sharePng,
        onShareIntentLaunched = viewModel::consumeShareIntent,
        onRegionTapped = viewModel::onRegionTapped,
        onDismissEntries = viewModel::dismissEntries,
        selector = {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(vertical = 4.dp)) {
                SelectorDropdown(
                    label = groupingName(grouping),
                    tag = "seasonality_grouping",
                ) { close ->
                    GROUPINGS.forEach { (key, name) ->
                        DropdownMenuItem(text = { Text(name) }, onClick = { close(); grouping = key })
                    }
                }
                SelectorDropdown(
                    label = categoryName(category),
                    tag = "seasonality_category",
                ) { close ->
                    SEASONALITY_CATEGORIES.forEach { (key, name) ->
                        DropdownMenuItem(text = { Text(name) }, onClick = { close(); category = key })
                    }
                }
                SelectorDropdown(
                    label = activityName(activity),
                    tag = "seasonality_activity",
                ) { close ->
                    ACTIVITIES.forEach { (key, name) ->
                        DropdownMenuItem(text = { Text(name) }, onClick = { close(); activity = key })
                    }
                }
            }
        },
        table = { result -> SeasonalityTable(result) },
    )
}

@Composable
private fun SeasonalityTable(result: JSONObject) {
    val context = LocalContext.current
    Text(
        text = result.getString("title"),
        style = MaterialTheme.typography.titleMedium,
        modifier = Modifier.padding(top = 8.dp),
    )
    val series = result.getJSONArray("series")
    val rows = result.getJSONArray("rows")
    val columns = result.getJSONArray("columns")
    // The row's own label field follows the grouping (month / weekday /
    // pay_period) - the typed result names it in label_key. Reading the
    // fixed "month" field crashed the app on the weekday and pay-period
    // groupings (issue #62).
    val labelKey = result.getString("label_key")
    val seriesKeys = (0 until series.length()).map { series.getJSONArray(it).getString(0) }
    val seriesLabels = (0 until series.length()).map { series.getJSONArray(it).getString(1) }
    val header = buildString {
        append(columns.getJSONArray(0).getString(1))
        seriesLabels.forEach { append("  \u00b7  ").append(it) }
    }
    Text(
        text = header,
        style = MaterialTheme.typography.bodyMedium,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
    )
    for (index in 0 until rows.length()) {
        val row = rows.getJSONObject(index)
        val values = buildString {
            seriesKeys.forEachIndexed { position, key ->
                if (position > 0) append("  \u00b7  ")
                append(row.getDouble(key))
            }
            append(" h")
        }
        ReportRow(context, row.getString(labelKey), values, "seasonality_row_$index")
    }
}

private fun groupingName(grouping: String): String =
    GROUPINGS.first { it.first == grouping }.second

private fun activityName(activity: String): String =
    ACTIVITIES.first { it.first == activity }.second

private fun categoryName(category: String?): String =
    SEASONALITY_CATEGORIES.first { it.first == category }.second
