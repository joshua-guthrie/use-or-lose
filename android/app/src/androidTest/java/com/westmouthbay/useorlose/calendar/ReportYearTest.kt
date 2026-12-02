package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StoreDigest
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/**
 * I18 Phase 2 (T-PREF-YEAR-01 core): the report-year selector switches the
 * report year without changing any ledger data.
 */
class ReportYearTest : CalendarUiTestBase() {

    @Before
    fun addAPriorYear() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        val ledger = """
            {
              "schema_version": 1,
              "leave_year": 2025,
              "leave_year_start": "2025-01-01",
              "leave_year_end": "2025-12-31",
              "starting_balances": {"annual": 30.0},
              "carryover_from_previous_year": {},
              "pay_periods": [],
              "transactions": []
            }
        """.trimIndent()
        runBlocking {
            val opened = coordinator.open()
            assertTrue(opened is OpenResult.Ready)
            val snapshot = (opened as OpenResult.Ready).snapshot
            val candidate = com.westmouthbay.useorlose.storage.StoreCandidate(snapshot.files)
                .put("leave_years/2025.json", ledger)
            val published = coordinator.publish(candidate, snapshot.generationId, "prior-year-fixture")
            assertTrue(published is com.westmouthbay.useorlose.storage.PublishResult.Published)
        }
    }

    @Test
    fun switchingTheReportYearLeavesTheLedgerUntouched() {
        val coordinator = StoreCoordinator(
            StorePaths.forContext(InstrumentationRegistry.getInstrumentation().targetContext),
        )
        val before = runBlocking {
            StoreDigest.treeOfStrings((coordinator.open() as OpenResult.Ready).snapshot.files)
        }
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.onNodeWithText("Monthly usage").assertIsDisplayed()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("reports_year").fetchSemanticsNodes().isNotEmpty()
        }
        // The default report year is the displayed year (2026).
        composeRule.onNodeWithText("Year 2026", substring = true).assertIsDisplayed()
        composeRule.onNodeWithTag("reports_year").performClick()
        composeRule.onNodeWithText("2025").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Year 2025", substring = true).fetchSemanticsNodes().isNotEmpty()
        }
        val after = runBlocking {
            StoreDigest.treeOfStrings((coordinator.open() as OpenResult.Ready).snapshot.files)
        }
        assertEquals(before, after)
    }
}
