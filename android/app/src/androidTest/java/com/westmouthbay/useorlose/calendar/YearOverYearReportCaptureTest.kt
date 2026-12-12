package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import org.junit.Test

/**
 * Issue #110 evidence captures for the Year over year report rows: the
 * before capture shows the old "year · date · hours" rows (the year three
 * times), the after capture shows the cleaned-up "full date + hours" rows.
 * Renders from the pinned fixture with the frozen clock, plus the two
 * prior years the test seeds, and saves PNGs under `qa/I110/`.
 */
class YearOverYearReportCaptureTest : CalendarUiTestBase() {

    override fun captureDirectory(): String = "qa/I110"

    @Test
    fun yoyReportRowsCapture() {
        // Seed 2024 and 2025 ledgers so all three year rows render.
        val context = androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        fun ledger(year: Int, opening: Double, usedOn: String, hours: Double): String = """
            {
              "schema_version": 1,
              "leave_year": $year,
              "leave_year_start": "$year-01-01",
              "leave_year_end": "$year-12-31",
              "starting_balances": {"annual": $opening},
              "carryover_from_previous_year": {},
              "pay_periods": [],
              "transactions": [
                {"id": "yoy-$year", "date": "$usedOn", "category": "annual",
                 "direction": "used", "hours": $hours, "status": "approved"}
              ]
            }
        """.trimIndent()
        kotlinx.coroutines.runBlocking {
            val opened = coordinator.open() as com.westmouthbay.useorlose.storage.OpenResult.Ready
            val candidate = StoreCandidate(opened.snapshot.files)
                .put("leave_years/2024.json", ledger(2024, 20.0, "2024-02-29", 1.0))
                .put("leave_years/2025.json", ledger(2025, 30.0, "2025-02-28", 2.0))
            val published = coordinator.publish(candidate, opened.snapshot.generationId, "yoy-capture")
            check(published is com.westmouthbay.useorlose.storage.PublishResult.Published)
        }
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Month report").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("reports_yoy").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("yoy_row_2024").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("yoy_row_2024").performScrollTo()
        composeRule.waitForIdle()
        Thread.sleep(2_000)
        capture("yoy-rows")
    }
}
