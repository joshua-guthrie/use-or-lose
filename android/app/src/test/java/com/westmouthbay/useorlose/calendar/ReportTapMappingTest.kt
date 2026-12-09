package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.DayEntry
import com.westmouthbay.useorlose.core.HistoryRow
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlinx.coroutines.runBlocking
import java.time.LocalDate

/**
 * Row 8 tap wiring, admission brief §2.2: the key -> contributor mapping with
 * canned region lists and typed results. Pure - no device, no bridge.
 */
class ReportTapMappingTest {

    private fun resource(name: String): String =
        checkNotNull(javaClass.classLoader?.getResource("renderer/hit_regions/$name")) {
            "missing resource $name"
        }.readText(Charsets.UTF_8)

    private fun regions(name: String): List<com.westmouthbay.useorlose.core.HitRegion> {
        val array = JSONArray(resource(name))
        return (0 until array.length()).map { index ->
            val json = array.getJSONObject(index)
            com.westmouthbay.useorlose.core.HitRegion(
                key = json.getString("key"),
                x0 = json.getInt("x0"),
                y0 = json.getInt("y0"),
                x1 = json.getInt("x1"),
                y1 = json.getInt("y1"),
            )
        }
    }

    private fun tx(
        id: String,
        date: String,
        category: String = "annual",
        direction: String = "used",
        hours: Double = 2.0,
        description: String = "",
    ): JSONObject = JSONObject()
        .put("id", id)
        .put("date", date)
        .put("category", category)
        .put("direction", direction)
        .put("hours", hours)
        .put("description", description)

    private fun historyRow(date: LocalDate, id: String, category: String, hours: Double): HistoryRow =
        HistoryRow(
            year = date.year,
            date = date,
            category = category,
            direction = "used",
            hours = hours,
            status = "approved",
            source = "manual",
            description = "",
            kind = "ordinary",
            id = id,
            effective = true,
            editable = true,
        )

    // --- golden coverage -------------------------------------------------

    @Test
    fun goldensCarryThePinnedRegionCounts() {
        assertEquals(26, regions("balance-annual.json").size)
        assertEquals(364, regions("heatmap-year.json").size)
        assertEquals(396, regions("heatmap-month.json").size)
    }

    // --- balance ---------------------------------------------------------

    @Test
    fun balanceIdentityMatchesAPeriodEndAndIgnoresOthers() {
        val result = JSONObject()
            .put("category", "annual")
            .put("points", JSONArray().put(JSONArray().put("2026-01-24").put("92.00")))
        assertTrue(ReportTapMapping.hasIdentity("balance", "period_end=2026-01-24", result))
        assertFalse(ReportTapMapping.hasIdentity("balance", "period_end=2026-02-07", result))
    }

    @Test
    fun balanceEntriesAreCategoryScopedAndSorted() {
        val result = JSONObject().put("category", "annual")
        val rows = listOf(
            historyRow(LocalDate.parse("2026-01-14"), "b", "sick", 4.0),
            historyRow(LocalDate.parse("2026-01-12"), "a", "annual", 8.0),
            historyRow(LocalDate.parse("2026-01-12"), "a2", "annual", 1.0),
        )
        val entries = ReportTapMapping.balanceEntries(result, rows)
        assertEquals(
            listOf("a" to 8.0, "a2" to 1.0),
            entries.map { it.entry.id to it.entry.hours },
        )
        assertEquals(LocalDate.parse("2026-01-12"), entries[0].date)
    }

    // --- seasonality -----------------------------------------------------

    @Test
    fun seasonalityMonthBucketFiltersByMonthKey() = runBlocking {
        val result = JSONObject()
            .put("grouping", "month")
            .put("label_key", "month")
            .put(
                "rows",
                JSONArray().put(JSONObject().put("month", "Jan 2026").put("month_key", "2026-01")),
            )
            .put(
                "transactions",
                JSONArray()
                    .put(tx("t1", "2026-01-13"))
                    .put(tx("t2", "2026-02-02"))
                    .put(tx("t3", "2026-01-30")),
            )
        val entries = ReportTapMapping.entriesFor("seasonality", "month=Jan 2026", result) { _, _ -> emptyList() }
        assertEquals(listOf("t1", "t3"), entries.map { it.entry.id })
    }

    @Test
    fun seasonalityWeekdayBucketMatchesTheFullWeekdayName() = runBlocking {
        // 2026-01-12 is a Monday.
        val result = JSONObject()
            .put("grouping", "weekday")
            .put("label_key", "weekday")
            .put("rows", JSONArray().put(JSONObject().put("weekday", "Monday")))
            .put(
                "transactions",
                JSONArray()
                    .put(tx("mon", "2026-01-12"))
                    .put(tx("tue", "2026-01-13")),
            )
        val entries = ReportTapMapping.entriesFor("seasonality", "weekday=Monday", result) { _, _ -> emptyList() }
        assertEquals(listOf("mon"), entries.map { it.entry.id })
    }

    @Test
    fun seasonalityPayPeriodBucketMatchesTheStartEndRange() = runBlocking {
        val result = JSONObject()
            .put("grouping", "pay_period")
            .put("label_key", "pay_period")
            .put(
                "rows",
                JSONArray().put(
                    JSONObject()
                        .put("pay_period", 1)
                        .put("start_date", "2026-01-11")
                        .put("end_date", "2026-01-24"),
                ),
            )
            .put(
                "transactions",
                JSONArray()
                    .put(tx("in", "2026-01-13"))
                    .put(tx("out", "2026-01-25"))
                    .put(tx("edge", "2026-01-24")),
            )
        val entries = ReportTapMapping.entriesFor("seasonality", "pay_period=1", result) { _, _ -> emptyList() }
        assertEquals(listOf("in", "edge"), entries.map { it.entry.id })
    }

    @Test
    fun seasonalityUnknownLabelIsANoOp() {
        val result = JSONObject()
            .put("grouping", "month")
            .put("label_key", "month")
            .put("rows", JSONArray().put(JSONObject().put("month", "Jan 2026").put("month_key", "2026-01")))
            .put("transactions", JSONArray().put(tx("t1", "2026-01-13")))
        assertFalse(ReportTapMapping.hasIdentity("seasonality", "month=Mar 2026", result))
    }

    // --- heatmap ---------------------------------------------------------

    @Test
    fun heatmapDayOpensThatDatesEffectiveHistoryRows() = runBlocking {
        val result = JSONObject().put("rows", JSONArray().put(JSONObject().put("date", "2026-01-13")))
        val entries = ReportTapMapping.entriesFor("heatmap", "date=2026-01-13", result) { start, end ->
            assertEquals(LocalDate.parse("2026-01-13"), start)
            assertEquals(LocalDate.parse("2026-01-13"), end)
            listOf(
                historyRow(LocalDate.parse("2026-01-13"), "h1", "annual", 8.0),
            )
        }
        assertEquals(listOf("h1"), entries.map { it.entry.id })
    }

    @Test
    fun heatmapOutOfLeaveYearCellIsANoOp() {
        val result = JSONObject().put("rows", JSONArray().put(JSONObject().put("date", "2026-01-13")))
        assertFalse(ReportTapMapping.hasIdentity("heatmap", "date=2026-12-31", result))
    }

    @Test
    fun heatmapMonthGoldensIncludeBothMonthsCells() {
        val monthRegions = regions("heatmap-month.json")
        assertTrue(monthRegions.any { it.key == "date=2026-01-11" })
        assertTrue(monthRegions.any { it.key == "date=2026-02-15" })
    }

    // --- lifecycle -------------------------------------------------------

    @Test
    fun lifecycleCompMetricOpensItsAllocations() = runBlocking {
        val result = JSONObject()
            .put("summary", JSONArray().put(JSONObject().put("metric", "Comp Used")))
            .put(
                "allocations",
                JSONArray()
                    .put(
                        JSONObject()
                            .put("event_date", "2026-01-15")
                            .put("event_type", "used")
                            .put("hours", 2.0)
                            .put("transaction_id", "al1")
                            .put("allocation_method", "FIFO"),
                    )
                    .put(
                        JSONObject()
                            .put("event_date", "2026-01-10")
                            .put("event_type", "used")
                            .put("hours", 1.0)
                            .put("transaction_id", "al2")
                            .put("allocation_method", "FIFO"),
                    ),
            )
        val entries = ReportTapMapping.entriesFor("lifecycle", "metric=Comp Used", result) { _, _ -> emptyList() }
        // Sorted by (event_date, transaction_id).
        assertEquals(listOf("al2", "al1"), entries.map { it.entry.id })
        assertEquals(LocalDate.parse("2026-01-10"), entries[0].date)
    }

    @Test
    fun lifecycleNonCompMetricSelectsWithNoEntries() = runBlocking {
        val result = JSONObject()
            .put("summary", JSONArray().put(JSONObject().put("metric", "Net Comp Change")))
            .put("allocations", JSONArray())
        assertTrue(ReportTapMapping.hasIdentity("lifecycle", "metric=Net Comp Change", result))
        val entries = ReportTapMapping.entriesFor("lifecycle", "metric=Net Comp Change", result) { _, _ -> emptyList() }
        assertTrue(entries.isEmpty())
    }

    // --- cumulative ------------------------------------------------------

    @Test
    fun cumulativeDateFiltersTheTypedTransactions() = runBlocking {
        val result = JSONObject()
            .put("points", JSONArray().put(JSONObject().put("date", "2026-01-13").put("hours", 17.0)))
            .put(
                "transactions",
                JSONArray()
                    .put(tx("c1", "2026-01-13", category = "annual"))
                    .put(tx("c2", "2026-01-14", category = "annual"))
                    .put(tx("c3", "2026-01-13", category = "sick")),
            )
        val entries = ReportTapMapping.entriesFor("cumulative", "date=2026-01-13", result) { _, _ -> emptyList() }
        assertEquals(listOf("c1", "c3"), entries.map { it.entry.id })
    }

    // --- comparison stays unwired ----------------------------------------

    @Test
    fun comparisonHasNoTapIdentityInThisSlice() {
        val result = JSONObject()
            .put("points", JSONArray().put(JSONArray().put("2024").put("2024-02-29").put("19.00")))
        assertFalse(ReportTapMapping.hasIdentity("comparison", "year=2024", result))
    }

    // --- shared row conversion -------------------------------------------

    @Test
    fun historyRowConvertsToTheDayEntryShape() {
        val converted = historyRow(LocalDate.parse("2026-01-13"), "id-1", "annual", 8.0).toDayEntry()
        val expected = DayEntry(
            id = "id-1",
            category = "annual",
            direction = "used",
            hours = 8.0,
            status = "approved",
            source = "manual",
            description = "",
        )
        assertEquals(expected, converted)
    }
}
