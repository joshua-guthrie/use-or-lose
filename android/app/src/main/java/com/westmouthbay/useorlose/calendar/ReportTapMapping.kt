package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.DayEntry
import com.westmouthbay.useorlose.core.HistoryRow
import org.json.JSONObject
import java.time.LocalDate
import java.time.format.TextStyle
import java.util.Locale

/**
 * One read-only contributor row for the entries screen: the [DayEntry] fields
 * plus the date the entry belongs to. [DayEntry] itself carries no date, so
 * the date rides alongside here and the screen sorts by (date, id).
 */
data class ReportEntry(
    val date: LocalDate,
    val entry: DayEntry,
)

/**
 * Row 8 tap wiring, admission brief §2: resolve a tapped hit-region key to the
 * contributor rows behind it. Pure membership selection over the typed result
 * (or the already-bridged `history` read) - this object never recomputes
 * report values or hit geometry.
 *
 * A key with no matching typed-result identity is a no-op ([hasIdentity]
 * false); a key with an identity but zero rows still opens the (empty)
 * entries screen.
 */
object ReportTapMapping {

    /** Whether [key] names a real identity in [result] for [family]. */
    fun hasIdentity(family: String, key: String, result: JSONObject): Boolean =
        when (family) {
            "balance" -> periodEndPoint(key.removePrefix("period_end="), result) != null
            "seasonality" -> seasonalityRow(key, result) != null
            "heatmap" -> result.optJSONArray("rows")?.hasDate(key.removePrefix("date=")) == true
            "cumulative" -> result.optJSONArray("points")?.hasDate(key.removePrefix("date=")) == true
            else -> false
        }

    /**
     * Resolve the tapped key to contributor rows. [historyFor] is the
     * already-bridged `CoreRead.history` read scoped by the caller (balance
     * uses the leave-year bounds from `reports`; heatmap uses the single
     * day). The typed-result rows are already sorted (date, id); history
     * rows are re-filtered to `effective` and sorted (date, id).
     */
    suspend fun entriesFor(
        family: String,
        key: String,
        result: JSONObject,
        historyFor: suspend (LocalDate, LocalDate) -> List<HistoryRow>,
    ): List<ReportEntry> = when (family) {
        "seasonality" -> seasonalityEntries(key, result)
        "heatmap" -> {
            val iso = key.removePrefix("date=")
            if (!result.optJSONArray("rows").hasDate(iso)) emptyList()
            else historyFor(LocalDate.parse(iso), LocalDate.parse(iso))
                .filter { it.effective }
                .sortedWith(compareBy({ it.date }, { it.id }))
                .map { ReportEntry(it.date, it.toDayEntry()) }
        }

        "cumulative" -> {
            val iso = key.removePrefix("date=")
            if (!result.optJSONArray("points").hasDate(iso)) emptyList()
            else transactions(result)
                .filter { it.optString("date") == iso }
                .map { tx -> ReportEntry(LocalDate.parse(tx.getString("date")), DayEntry.fromJson(tx)) }
        }

        else -> emptyList()
    }

    /** Balance: the caller supplies the leave-year rows from `history`. */
    fun balanceEntries(result: JSONObject, rows: List<HistoryRow>): List<ReportEntry> {
        val category = result.getString("category")
        return rows
            .filter { it.effective && it.category == category }
            .sortedWith(compareBy({ it.date }, { it.id }))
            .map { ReportEntry(it.date, it.toDayEntry()) }
    }

    private fun seasonalityEntries(key: String, result: JSONObject): List<ReportEntry> {
        val row = seasonalityRow(key, result) ?: return emptyList()
        val grouping = result.optString("grouping", "month")
        val transactions = transactions(result)
        val selected = when (grouping) {
            "month" -> {
                val prefix = row.optString("month_key")
                transactions.filter { it.optString("date").startsWith(prefix) }
            }
            "weekday" -> {
                val label = row.optString("weekday")
                transactions.filter { tx ->
                    weekdayName(LocalDate.parse(tx.getString("date"))) == label
                }
            }
            "pay_period" -> {
                val start = LocalDate.parse(row.getString("start_date"))
                val end = LocalDate.parse(row.getString("end_date"))
                transactions.filter { tx ->
                    val date = LocalDate.parse(tx.getString("date"))
                    !date.isBefore(start) && !date.isAfter(end)
                }
            }
            else -> emptyList()
        }
        return selected.map { tx -> ReportEntry(LocalDate.parse(tx.getString("date")), DayEntry.fromJson(tx)) }
    }

    private fun seasonalityRow(key: String, result: JSONObject): JSONObject? {
        val labelKey = result.optString("label_key")
        if (labelKey.isEmpty() || !key.contains("=")) return null
        val label = key.substringAfter("=")
        return result.optJSONArray("rows").toList().firstOrNull { it.optString(labelKey) == label }
    }

    private fun periodEndPoint(iso: String, result: JSONObject): JSONObject? {
        val points = result.optJSONArray("points") ?: return null
        for (index in 0 until points.length()) {
            val point = points.optJSONArray(index) ?: continue
            if (point.length() > 0 && point.optString(0) == iso) {
                return JSONObject().put("period_end", iso)
            }
        }
        return null
    }

    private fun transactions(result: JSONObject): List<JSONObject> =
        result.optJSONArray("transactions").toList()

    private fun org.json.JSONArray?.hasDate(iso: String): Boolean =
        this != null && (0 until length()).any { index ->
            optJSONObject(index)?.optString("date") == iso
        }

    private fun org.json.JSONArray?.toList(): List<JSONObject> {
        if (this == null) return emptyList()
        return (0 until length()).mapNotNull { index -> optJSONObject(index) }
    }

    private fun weekdayName(date: LocalDate): String =
        date.dayOfWeek.getDisplayName(TextStyle.FULL, Locale.getDefault())
}

/** Convert a bridge history row to the entries-screen row model. */
fun HistoryRow.toDayEntry(): DayEntry = DayEntry(
    id = id.ifEmpty { null },
    category = category,
    direction = direction,
    hours = hours,
    status = status,
    source = source,
    description = description,
)
