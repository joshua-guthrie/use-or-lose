package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.printToLog
import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/**
 * Coordinator diagnostic (not part of the I184 record): dump exactly what
 * the Summary screen renders after switching the report year to 2027 and
 * reopening the Summary, so the failing
 * changingTheSelectedYearNeverShowsThePriorHeadline can be triaged with
 * device evidence instead of speculation. Deleted after the triage.
 */
class Summary2027DebugTest : CalendarUiTestBase() {

    override fun captureDirectory(): String = "qa/I184-debug"

    @Before
    fun addASecondYear() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        val ledger = """
            {
              "schema_version": 1,
              "leave_year": 2027,
              "leave_year_start": "2027-01-10",
              "leave_year_end": "2028-01-08",
              "starting_balances": {"annual": 50.0},
              "carryover_from_previous_year": {},
              "pay_periods": [],
              "transactions": []
            }
        """.trimIndent()
        runBlocking {
            val opened = coordinator.open()
            assertTrue(opened is OpenResult.Ready)
            val snapshot = (opened as OpenResult.Ready).snapshot
            val candidate = StoreCandidate(snapshot.files)
                .put("leave_years/2027.json", ledger)
            val published = coordinator.publish(candidate, snapshot.generationId, "summary-second-year")
            assertTrue(published is com.westmouthbay.useorlose.storage.PublishResult.Published)
        }
    }

    @Test
    fun dumpWhatThe2027SummaryShows() {
        setAppContent()
        waitForBalanceCard()

        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("reports_year").fetchSemanticsNodes().isNotEmpty()
        }
        println("SUMMARY2027DBG list-screen-ready")
        composeRule.onNodeWithTag("reports_year").performClick()
        composeRule.onNodeWithText("2027").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Year 2027", substring = true).fetchSemanticsNodes().isNotEmpty()
        }
        println("SUMMARY2027DBG year-2027-selected")

        composeRule.onNodeWithTag("reports_summary").performScrollTo().performClick()
        println("SUMMARY2027DBG summary-clicked")

        // Give the load a generous window, then dump the whole screen.
        val found = runCatching {
            composeRule.waitUntil(15_000) {
                composeRule.onAllNodesWithTag("summary_taken_through_today").fetchSemanticsNodes().isNotEmpty() ||
                    composeRule.onAllNodesWithTag("summary_unavailable").fetchSemanticsNodes().isNotEmpty()
            }
            true
        }.getOrDefault(false)
        println("SUMMARY2027DBG row-or-unavailable-found=$found")
        Thread.sleep(2_000)
        dismissAnrDialogs()
        println("SUMMARY2027DBG tree:\n" + composeRule.onRoot().printToString())
        capture("summary-2027-debug")
        println("SUMMARY2027DBG done")
    }
}
