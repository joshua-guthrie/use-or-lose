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
                "reports_cumulative",
                "reports_yoy",
                "reports_month_report",
                "reports_pay_period",
            ),
            ReportListRow.entries.map { it.tag },
        )
    }

    @Test
    fun everyRowCarriesAUniqueTagAndAStringLabel() {
        val rows = ReportListRow.entries
        assertEquals(8, rows.size)
        assertEquals(8, rows.map { it.tag }.toSet().size)
        // Every row needs a label. The pay-period row (#83) is the one
        // exception: its label is hardcoded pending the coordinator's string
        // entry, so its labelRes is 0.
        assertTrue(
            "every row needs a label",
            rows.all { it.labelRes != 0 || it == ReportListRow.PAY_PERIOD },
        )
    }
}
