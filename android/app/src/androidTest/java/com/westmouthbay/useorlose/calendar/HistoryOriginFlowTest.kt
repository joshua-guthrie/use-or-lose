package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Generated history rows link to their maintenance workflows: accruals open
 * the accrual editor, carryover opens the reconciliation review, and
 * test-only forced-balance and expiration rows open Force Balance and
 * Expirations. Back returns to the same history detail; system rows never
 * offer Correct or Delete, and opening an origin writes nothing.
 */
class HistoryOriginFlowTest : CalendarUiTestBase() {

    override fun fixtureAssets(): List<String> = CalendarDeveloperConfig.historyFixtureAssets

    override fun assetPrefix(): String = CalendarDeveloperConfig.HISTORY_FIXTURE_PREFIX

    override fun fixtureBalanceText(): String = "100.00 h"

    private fun openHistory() {
        composeRule.onNodeWithTag("calendar_menu_button").performClick()
        composeRule.onNodeWithText("Transactions").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("history_range")).fetchSemanticsNodes().isNotEmpty()
        }
    }

    private fun generationId(): String = runBlocking {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        (StoreCoordinator(StorePaths.forContext(context)).open() as OpenResult.Ready).snapshot.generationId
    }

    /** Exit History to the Calendar and reopen it for the next row. */
    private fun backToCalendarAndReopenHistory() {
        composeRule.onNode(hasContentDescription("Back to Calendar")).performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("calendar_menu_button")).fetchSemanticsNodes().isNotEmpty()
        }
        openHistory()
    }

    @Test
    fun accrualAndCarryoverRowsOpenTheirWorkflowsAndBackReturnsToDetail() {
        setAppContent()
        waitForBalanceCard()
        // Browse to January 2027, where the accrual and carryover rows live.
        composeRule.onNodeWithTag("calendar_month_selector").performClick()
        composeRule.onNodeWithText("2026").performClick()
        composeRule.onNodeWithText("2027").performClick()
        composeRule.onNodeWithText("January").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("January 2027").fetchSemanticsNodes().isNotEmpty()
        }
        openHistory()
        val before = generationId()

        // An accrual row shows the notice plus the accrual-editor action.
        composeRule.onNodeWithTag("history_row_2027-01-09_annual_earned").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Transaction details").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText(
            "This entry was generated automatically and cannot be edited here.",
        ).assertIsDisplayed()
        composeRule.onNodeWithText("Correct entry").assertDoesNotExist()
        composeRule.onNodeWithText("Delete entry").assertDoesNotExist()
        composeRule.onNodeWithTag("history_origin_accrual").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Change accrual").fetchSemanticsNodes().isNotEmpty()
        }
        assertEquals(generationId(), before)
        composeRule.onNode(hasContentDescription("Back to Calendar")).performClick()

        // A carryover-generated row opens the reconciliation review.
        backToCalendarAndReopenHistory()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("history_row_2027-01-10_annual_starting_balance"))
                .fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("history_row_2027-01-10_annual_starting_balance").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Transaction details").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("history_origin_carryover").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Carryover review").fetchSemanticsNodes().isNotEmpty()
        }
        assertEquals(generationId(), before)
        composeRule.onNode(hasContentDescription("Back to Calendar")).performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Transaction details").fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test
    fun forcedBalanceAndExpirationRowsOpenTheirWorkflows() {
        setAppContent()
        waitForBalanceCard()
        // Test-only generation: forced-balance and expiration rows.
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        runBlocking {
            val snapshot = (coordinator.open() as OpenResult.Ready).snapshot
            val ledger = JSONObject(snapshot.files.getValue("leave_years/2026.json"))
            val rows = ledger.getJSONArray("transactions")
            rows.put(
                JSONObject().put("id", "20260120-001").put("date", "2026-01-20")
                    .put("category", "annual").put("direction", "forced_increase")
                    .put("hours", 3.0).put("description", "Force").put("status", "reconciled")
                    .put("source", "forced-balance"),
            )
            rows.put(
                JSONObject().put("id", "20260121-001").put("date", "2026-01-21")
                    .put("category", "annual").put("direction", "expired")
                    .put("hours", 5.0).put("description", "Expired").put("status", "reconciled")
                    .put("source", "expiration-engine"),
            )
            val candidate = StoreCandidate(snapshot.files)
                .put("leave_years/2026.json", ledger.toString())
            assertTrue(coordinator.publish(candidate, snapshot.generationId, "origin-fixture") is com.westmouthbay.useorlose.storage.PublishResult.Published)
        }
        openHistory()
        val before = generationId()

        composeRule.onNodeWithTag("history_row_2026-01-20_annual_forced_increase").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Transaction details").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("history_origin_force_balance").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Force Balance").fetchSemanticsNodes().isNotEmpty()
        }
        assertEquals(generationId(), before)
        composeRule.onNode(hasContentDescription("Back to Calendar")).performClick()

        backToCalendarAndReopenHistory()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("history_row_2026-01-21_annual_expired"))
                .fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("history_row_2026-01-21_annual_expired").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Transaction details").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("history_origin_expirations").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Expiring leave").fetchSemanticsNodes().isNotEmpty()
        }
        assertEquals(generationId(), before)
        composeRule.onNode(hasContentDescription("Back to Calendar")).performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Transaction details").fetchSemanticsNodes().isNotEmpty()
        }
    }
}
