package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextClearance
import androidx.compose.ui.test.performTextInput
import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertTrue
import org.junit.Test
import org.json.JSONObject

/**
 * T-CAL-HISTORY-01 and T-CAL-TX-01 on the device: the Transactions history
 * across the adjacent-ledger boundary, the per-row details without any
 * visible transaction id, and correction/deletion by the internal id.
 */
class HistoryFlowTest : CalendarUiTestBase() {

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

    @Test
    fun boundaryRowsAppearOnceEachWithoutVisibleIds() {
        setAppContent()
        waitForBalanceCard()
        // Browse to January 2027: the month spans the 2026/2027 boundary.
        composeRule.onNodeWithTag("calendar_month_selector").performClick()
        composeRule.onNodeWithText("2026").performClick()
        composeRule.onNodeWithText("2027").performClick()
        composeRule.onNodeWithText("January").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("January 2027").fetchSemanticsNodes().isNotEmpty()
        }
        openHistory()

        // Both boundary dates appear once each; no transaction id text is
        // ever rendered.
        composeRule.onNodeWithTag("history_row_2027-01-09_annual_used").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("history_row_2027-01-10_sick_used").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithText("20270109", substring = true).assertDoesNotExist()
        composeRule.onNodeWithText("20270110", substring = true).assertDoesNotExist()

        // The details show activity and source but no Record ID row.
        composeRule.onNodeWithTag("history_row_2027-01-09_annual_used").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Transaction details").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("2.00 h used", substring = true).performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithText("Record ID").assertDoesNotExist()
        // A08: the transaction-detail rows keep their full label and value
        // text without ellipsis.
        composeRule.onNodeWithText("2.00 h used", substring = false, useUnmergedTree = true)
            .assertTextFits("2.00 h used", maxLines = 1)

        // An empty range is explicit.
        composeRule.onNodeWithText("Back to details").assertDoesNotExist()
        composeRule.onNode(androidx.compose.ui.test.hasContentDescription("Back to Calendar")).performClick()
    }

    @Test
    fun emptyRangeIsExplicit() {
        setAppContent()
        waitForBalanceCard()
        openHistory()
        // The displayed month is January 2026 with no rows in February:
        // switch the range to a month with no activity.
        composeRule.onNodeWithTag("history_range").performScrollTo().performClick()
        pickDate("history_start", "January 1, 2026")
        pickDate("history_end", "January 10, 2026")
        composeRule.onNodeWithTag("history_apply").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("No entries in this range.").fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test
    fun invertedRangeIsRejected() {
        setAppContent()
        waitForBalanceCard()
        openHistory()
        composeRule.onNodeWithTag("history_range").performScrollTo().performClick()
        pickDate("history_start", "January 24, 2026")
        pickDate("history_end", "January 13, 2026")
        composeRule.onNodeWithTag("history_apply").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("The start date must not be after the end date.")
                .fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test
    fun correctionAndDeletionByHiddenId() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_month_selector").performClick()
        composeRule.onNodeWithText("2026").performClick()
        composeRule.onNodeWithText("2027").performClick()
        composeRule.onNodeWithText("January").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("January 2027").fetchSemanticsNodes().isNotEmpty()
        }
        openHistory()
        composeRule.onNodeWithTag("history_row_2027-01-09_annual_used").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Transaction details").fetchSemanticsNodes().isNotEmpty()
        }
        // Correct the 2 h row to 3 h.
        composeRule.onNodeWithTag("history_correct").performScrollTo().performClick()
        composeRule.onNodeWithTag("history_corrected_hours").performTextClearance()
        composeRule.onNodeWithTag("history_corrected_hours").performTextInput("3")
        composeRule.onNodeWithTag("history_reason").performTextInput("Payroll review")
        composeRule.onNodeWithTag("history_save_correction").performScrollTo().performClick()
        // After the publish the app returns to the Calendar; reopen history.
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("100.00 h").fetchSemanticsNodes().isNotEmpty()
        }
        openHistory()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodes(hasTestTag("history_row_2027-01-09_annual_used")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("3.00 h used", substring = true).performScrollTo().assertIsDisplayed()

        // Delete the same row, then confirm it is gone. The reviewed
        // balance preview must load before the confirmation is enabled.
        composeRule.onNodeWithTag("history_row_2027-01-09_annual_used").performClick()
        composeRule.onNodeWithTag("history_delete").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Delete entry?").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("history_delete_balance_on_entry_date"))
                .fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("history_delete").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("100.00 h").fetchSemanticsNodes().isNotEmpty()
        }
        openHistory()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodes(hasTestTag("history_row_2027-01-09_annual_used"))
                .fetchSemanticsNodes().isEmpty() &&
                composeRule.onAllNodes(hasTestTag("history_row_2027-01-10_sick_used"))
                .fetchSemanticsNodes().isNotEmpty()
        }
        // The stored ledger no longer holds the row.
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        val files = runBlocking {
            val opened = coordinator.open()
            (opened as com.westmouthbay.useorlose.storage.OpenResult.Ready).snapshot.files
        }
        val ledger = JSONObject(files.getValue("leave_years/2026.json"))
        val rows = ledger.getJSONArray("transactions")
        val annualUse = (0 until rows.length()).map { rows.getJSONObject(it) }
            .filter {
                it.optString("date") == "2027-01-09" && it.optString("category") == "annual" &&
                    it.optString("direction") == "used"
            }
        assertTrue(annualUse.isEmpty())
    }
    private fun pickDate(tag: String, dayText: String) {
        composeRule.onNodeWithTag(tag).performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("${tag}_confirm")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onAllNodesWithText(dayText, substring = true).onFirst().performClick()
        composeRule.onNodeWithTag("${tag}_confirm").performClick()
    }
}

/**
 * Evidence captures for the I09 history screens, rendered from the pinned
 * history fixture, for the image-agent mockup comparison.
 */
class HistoryVisualCaptureTest : CalendarUiTestBase() {

    override fun fixtureAssets(): List<String> = CalendarDeveloperConfig.historyFixtureAssets

    override fun assetPrefix(): String = CalendarDeveloperConfig.HISTORY_FIXTURE_PREFIX

    override fun fixtureBalanceText(): String = "100.00 h"

    @OptIn(androidx.compose.ui.test.ExperimentalTestApi::class)
    @Test
    fun captureHistoryScreens() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_month_selector").performClick()
        composeRule.onNodeWithText("2026").performClick()
        composeRule.onNodeWithText("2027").performClick()
        composeRule.onNodeWithText("January").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("January 2027").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("calendar_menu_button").performClick()
        composeRule.onNodeWithText("Transactions").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("history_range")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.waitForIdle()
        capture("history-list")
        composeRule.onNodeWithTag("history_row_2027-01-09_annual_used").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Transaction details").fetchSemanticsNodes().isNotEmpty()
        }
        capture("history-detail")
        composeRule.onNodeWithTag("history_correct").performScrollTo().performClick()
        composeRule.onNodeWithTag("history_corrected_hours").performTextClearance()
        composeRule.onNodeWithTag("history_corrected_hours").performTextInput("3")
        composeRule.onNodeWithTag("history_reason").performTextInput("Payroll review")
        composeRule.waitForIdle()
        capture("history-correct")
        composeRule.onNodeWithText("Back to details").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Transaction details").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("history_delete").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Delete entry?").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("history_delete_balance_on_entry_date"))
                .fetchSemanticsNodes().isNotEmpty()
        }
        capture("history-delete")
    }

}
