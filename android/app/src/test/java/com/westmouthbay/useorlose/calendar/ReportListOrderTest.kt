package com.westmouthbay.useorlose.calendar

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Issue #59: the Reports list order is pinned data. Balance charts is the
 * first option; the remaining rows keep the 8B admission order. Pure - no
 * device, no Compose.
 */
class ReportListOrderTest {

    @Test
    fun balanceChartsIsFirstAndTheRestKeepsTheAdmissionOrder() {
        assertEquals(
            listOf(
                "reports_balance",
                "reports_summary",
                "reports_seasonality",
                "reports_heatmap",
                "reports_lifecycle",
                "reports_cumulative",
                "reports_yoy",
                "reports_month_report",
            ),
            ReportListRow.entries.map { it.tag },
        )
    }

    @Test
    fun everyRowCarriesAUniqueTagAndAStringLabel() {
        val rows = ReportListRow.entries
        assertEquals(8, rows.size)
        assertEquals(8, rows.map { it.tag }.toSet().size)
        assertTrue("every row needs a string resource label", rows.all { it.labelRes != 0 })
    }
}
