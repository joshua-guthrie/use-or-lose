package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextClearance
import androidx.compose.ui.test.performTextInput
import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StoreDigest
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * T-CAL-TX-01 on the Editable fixture: correct the 1 h annual row by its
 * descriptive activity (89.00 h → 88.00 h with the id surviving and the other 2.00 h
 * row untouched), then delete it after reviewing the two projected balances
 * (90 h as of the entry date and 243 h at the stored year end — the Android
 * boundary's corrected close). The out-of-year rejection assertions ride
 * with the R3 core validation change.
 */
class HistoryEditableFlowTest : CalendarUiTestBase() {

    override fun fixtureAssets(): List<String> = CalendarDeveloperConfig.editableFixtureAssets

    override fun assetPrefix(): String = CalendarDeveloperConfig.EDITABLE_FIXTURE_PREFIX

    override fun fixtureBalanceText(): String = "89.00 h"

    private fun openHistory() {
        composeRule.onNodeWithTag("calendar_menu_button").performClick()
        composeRule.onNodeWithText("Transactions").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("history_range")).fetchSemanticsNodes().isNotEmpty()
        }
    }

    private fun storedLedger(): JSONObject {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val files = runBlocking {
            (StoreCoordinator(StorePaths.forContext(context)).open() as OpenResult.Ready).snapshot.files
        }
        return JSONObject(files.getValue("leave_years/2026.json"))
    }

    @Test
    fun editableAnnualCorrectionAndReviewedDeletion() {
        setAppContent()
        waitForBalanceCard()
        openHistory()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("history_row_2026-01-16_annual_used")).fetchSemanticsNodes().size >= 2
        }

        // Choose the 1 h row by its descriptive activity and correct it to 2 h.
        composeRule.onAllNodesWithText("1.00 h used").onFirst().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Transaction details").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("history_correct").performScrollTo().performClick()
        composeRule.onNodeWithTag("history_corrected_hours").performTextClearance()
        composeRule.onNodeWithTag("history_corrected_hours").performTextInput("2")
        composeRule.onNodeWithTag("history_reason").performTextInput("Payroll review")
        composeRule.onNodeWithTag("history_save_correction").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("88.00 h").fetchSemanticsNodes().isNotEmpty()
        }

        // The id survived with the corrected values; the other 2 h row is untouched.
        val afterCorrection = storedLedger()
        val rows = afterCorrection.getJSONArray("transactions")
        val corrected = (0 until rows.length()).map { rows.getJSONObject(it) }.single {
            it.optString("id") == "20260116-002"
        }
        assertEquals(2.0, corrected.getDouble("hours"), 0.001)
        assertEquals("Payroll review", corrected.optString("description"))
        assertEquals("correction", corrected.optString("source"))
        val untouched = (0 until rows.length()).map { rows.getJSONObject(it) }.single {
            it.optString("id") == "20260116-001"
        }
        assertEquals(2.0, untouched.getDouble("hours"), 0.001)
        assertEquals("manual", untouched.optString("source"))

        // Reopen history: the corrected row is the second 2 h row in
        // date/id order.
        openHistory()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("history_row_2026-01-16_annual_used")).fetchSemanticsNodes().size >= 2
        }
        composeRule.onAllNodesWithText("2.00 h used").get(1).performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Transaction details").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("history_delete").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Delete entry?").fetchSemanticsNodes().isNotEmpty()
        }
        // The reviewed balances show both cutoffs before confirmation.
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("history_delete_balance_on_entry_date"))
                .fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("history_delete_balance_on_entry_date").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("history_delete_balance_year_end").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithText("90.00 h", substring = true).assertIsDisplayed()
        composeRule.onNodeWithText("243.00 h", substring = true).assertIsDisplayed()

        composeRule.onNodeWithTag("history_delete").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("90.00 h").fetchSemanticsNodes().isNotEmpty()
        }

        // Only the chosen row was removed.
        val afterDelete = storedLedger()
        val ids = (0 until afterDelete.getJSONArray("transactions").length()).map {
            afterDelete.getJSONArray("transactions").getJSONObject(it).getString("id")
        }
        assertTrue("20260116-002" !in ids)
        assertTrue("20260116-001" in ids)
    }

    @Test
    fun inYearDateAndDirectionEditKeepsTheStoredId() {
        setAppContent()
        waitForBalanceCard()
        openHistory()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("history_row_2026-01-16_annual_used")).fetchSemanticsNodes().size >= 2
        }
        composeRule.onAllNodesWithText("1.00 h used").onFirst().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Transaction details").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("history_correct").performScrollTo().performClick()
        composeRule.onNodeWithTag("history_corrected_hours").performTextClearance()
        composeRule.onNodeWithTag("history_corrected_hours").performTextInput("1")
        pickDate("history_corrected_date", "January 17, 2026")
        composeRule.onNodeWithTag("history_corrected_direction").performScrollTo().performClick()
        composeRule.onNodeWithText("Earn").performClick()
        composeRule.onNodeWithTag("history_reason").performTextInput("Reclassified")
        composeRule.onNodeWithTag("history_save_correction").performScrollTo().performClick()
        // The corrected row moves off the Jan 16 cutoff: 89 h + 1 h = 90 h.
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("90.00 h").fetchSemanticsNodes().isNotEmpty()
        }

        val ledger = storedLedger()
        val rows = ledger.getJSONArray("transactions")
        val edited = (0 until rows.length()).map { rows.getJSONObject(it) }.single {
            it.optString("id") == "20260116-002"
        }
        assertEquals("2026-01-17", edited.getString("date"))
        assertEquals("earned", edited.getString("direction"))
        assertEquals(1.0, edited.getDouble("hours"), 0.001)
    }

    @Test
    fun outOfYearCorrectionsAreRejectedWithoutAWrite() {
        setAppContent()
        waitForBalanceCard()
        openHistory()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("history_row_2026-01-16_annual_used")).fetchSemanticsNodes().size >= 2
        }
        composeRule.onAllNodesWithText("1.00 h used").onFirst().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Transaction details").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("history_correct").performScrollTo().performClick()
        composeRule.onNodeWithTag("history_corrected_hours").performTextClearance()
        composeRule.onNodeWithTag("history_corrected_hours").performTextInput("2")
        composeRule.onNodeWithTag("history_reason").performTextInput("Payroll review")

        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        fun storeState(): Pair<String, String> = runBlocking {
            val snapshot = (coordinator.open() as OpenResult.Ready).snapshot
            snapshot.generationId to StoreDigest.treeOfStrings(snapshot.files)
        }
        val (generation, digest) = storeState()

        // Just outside the stored leave-year start (2026-01-11).
        pickDate("history_corrected_date", "January 10, 2026")
        composeRule.onNodeWithTag("history_save_correction").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText(
                "The corrected date must be within this entry's leave year.",
                substring = true,
            ).fetchSemanticsNodes().isNotEmpty()
        }
        assertEquals(generation to digest, storeState())

        // Just outside the stored leave-year end (2027-01-09).
        pickDateInYear("history_corrected_date", "January 2026", 2027, "January 10, 2027")
        composeRule.onNodeWithTag("history_save_correction").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText(
                "The corrected date must be within this entry's leave year.",
                substring = true,
            ).fetchSemanticsNodes().isNotEmpty()
        }
        assertEquals(generation to digest, storeState())

        // Keep entry preserves everything.
        composeRule.onNodeWithTag("history_back_details").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Transaction details").fetchSemanticsNodes().isNotEmpty()
        }
        assertEquals(generation to digest, storeState())
    }

    @Test
    fun dateAtTheStoredYearEndIsAccepted() {
        setAppContent()
        waitForBalanceCard()
        openHistory()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("history_row_2026-01-16_annual_used")).fetchSemanticsNodes().size >= 2
        }
        composeRule.onAllNodesWithText("1.00 h used").onFirst().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Transaction details").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("history_correct").performScrollTo().performClick()
        composeRule.onNodeWithTag("history_corrected_hours").performTextClearance()
        composeRule.onNodeWithTag("history_corrected_hours").performTextInput("1")
        // The stored 2026 leave year ends 2027-01-09 (inclusive).
        pickDateInYear("history_corrected_date", "January 2026", 2027, "January 9, 2027")
        composeRule.onNodeWithTag("history_reason").performTextInput("Moved to the boundary")
        composeRule.onNodeWithTag("history_save_correction").performScrollTo().performClick()
        // The moved row leaves the frozen Jan 16 cutoff: 89 h + 1 h = 90 h.
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("90.00 h").fetchSemanticsNodes().isNotEmpty()
        }

        val ledger = storedLedger()
        val rows = ledger.getJSONArray("transactions")
        val edited = (0 until rows.length()).map { rows.getJSONObject(it) }.single {
            it.optString("id") == "20260116-002"
        }
        assertEquals("2027-01-09", edited.getString("date"))
    }

    private fun pickDate(tag: String, dayText: String) {
        composeRule.onNodeWithTag(tag).performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("${tag}_confirm")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onAllNodesWithText(dayText, substring = true).onFirst().performClick()
        composeRule.onNodeWithTag("${tag}_confirm").performClick()
    }

    private fun pickDateInYear(tag: String, headerText: String, year: Int, dayText: String) {
        composeRule.onNodeWithTag(tag).performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("${tag}_confirm")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText(headerText).performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Navigate to year $year").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Navigate to year $year").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText(dayText, substring = true).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onAllNodesWithText(dayText, substring = true).onFirst().performClick()
        composeRule.onNodeWithTag("${tag}_confirm").performClick()
    }

}
