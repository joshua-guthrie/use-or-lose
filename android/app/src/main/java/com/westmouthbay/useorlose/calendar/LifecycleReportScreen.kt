package com.westmouthbay.useorlose.calendar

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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import org.json.JSONObject
import java.time.LocalDate

private val LIFECYCLE_VIEWS = listOf(
    "summary" to "Summary",
    "lots" to "Comp lots",
    "allocations" to "Allocation details",
    "matured" to "Expiration performance",
    "monthly_overtime_vs_comp" to "Monthly overtime/comp/credit",
    "monthly_comp" to "Monthly comp",
    "monthly_credit" to "Monthly credit",
)

/**
 * 8B Overtime, comp and credit (`T-REP-LIFE-01`): the view selector over the
 * shared lifecycle result's sections.
 */
@Composable
fun LifecycleReportScreen(
    viewModel: ReportChartViewModel,
    year: Int,
    onBack: () -> Unit,
    today: LocalDate,
) {
    val state by viewModel.state.collectAsState()
    var view by rememberSaveable { mutableStateOf("summary") }

    LaunchedEffect(year, view) {
        val request = JSONObject()
            .put("family", "lifecycle")
            .put("year", year)
            .put("profile", "analytics-1610")
        viewModel.begin("lifecycle", year, request, today)
    }

    ReportChartScreen(
        title = "Overtime, comp and credit",
        state = state,
        onBack = onBack,
        onShare = viewModel::sharePng,
        onShareIntentLaunched = viewModel::consumeShareIntent,
        onRegionTapped = viewModel::onRegionTapped,
        onDismissEntries = viewModel::dismissEntries,
        selector = {
            SelectorDropdown(
                label = LIFECYCLE_VIEWS.first { it.first == view }.second,
                tag = "lifecycle_view",
                modifier = Modifier.padding(vertical = 4.dp),
            ) { close ->
                LIFECYCLE_VIEWS.forEach { (key, name) ->
                    DropdownMenuItem(text = { Text(name) }, onClick = { close(); view = key })
                }
            }
        },
        table = { result -> LifecycleTable(result, view) },
    )
}

@Composable
private fun LifecycleTable(result: JSONObject, view: String) {
    val context = LocalContext.current
    Text(
        text = result.getString("title"),
        style = MaterialTheme.typography.titleMedium,
        modifier = Modifier.padding(top = 8.dp),
    )
    when (view) {
        "summary" -> {
            val summary = result.getJSONArray("summary")
            for (index in 0 until summary.length()) {
                val row = summary.getJSONObject(index)
                ReportRow(
                    context,
                    row.getString("metric"),
                    row.getDouble("full_leave_year").toString() + " " + row.getString("units"),
                    "lifecycle_summary_$index",
                )
            }
        }
        "lots" -> {
            val lots = result.getJSONArray("lots")
            for (index in 0 until lots.length()) {
                val row = lots.getJSONObject(index)
                ReportRow(
                    context,
                    row.getString("lot_id"),
                    "${row.getDouble("original")} h \u00b7 ${row.getDouble("used")} h used \u00b7 expires ${row.getString("expiration")}",
                    "lifecycle_lot_$index",
                )
            }
        }
        "allocations" -> {
            val allocations = result.getJSONArray("allocations")
            for (index in 0 until allocations.length()) {
                val row = allocations.getJSONObject(index)
                ReportRow(
                    context,
                    "${row.getString("event_type")} ${row.getString("event_date")} \u00b7 ${row.getDouble("hours")} h",
                    row.getString("transaction_id"),
                    "lifecycle_allocation_$index",
                )
            }
        }
        "matured" -> {
            val matured = result.getJSONArray("matured_summary")
            for (index in 0 until matured.length()) {
                val row = matured.getJSONObject(index)
                ReportRow(
                    context,
                    "Matured lots",
                    "${row.getDouble("matured_lots")} lots \u00b7 ${row.getDouble("used_before_expiration")} h used before expiration",
                    "lifecycle_matured_$index",
                )
            }
        }
        "monthly_overtime_vs_comp", "monthly_comp", "monthly_credit" -> {
            val key = when (view) {
                "monthly_comp" -> "monthly_comp"
                "monthly_credit" -> "monthly_credit"
                else -> "monthly_overtime_vs_comp"
            }
            val months = result.getJSONArray(key)
            for (index in 0 until months.length()) {
                val row = months.getJSONObject(index)
                val values = row.keys().asSequence().filter { it != "month" }
                    .joinToString("  \u00b7  ") { "$it ${row.getDouble(it)}" }
                ReportRow(context, row.getString("month"), values, "lifecycle_${view}_$index")
            }
        }
    }
}
