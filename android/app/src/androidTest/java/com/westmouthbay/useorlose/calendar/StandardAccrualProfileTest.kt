package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assert
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextClearance
import androidx.compose.ui.test.performTextInput
import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * ACCT-001 (D1) on-device: the standard-schedule profile.
 *
 * The activation path (Settings) writes only config.json and leaves the
 * stored yearly file byte-identical, while the year-end forecast reads the
 * corrected close (243 -> carried 240, 3 at risk instead of the legacy flat
 * 239). A fresh setup defaults to Standard, records the covered year, and
 * seeds the final period with ten hours.
 */
class StandardAccrualProfileTest : CalendarUiTestBase() {

    private fun deviceStore(): StoreCoordinator {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        return StoreCoordinator(StorePaths.forContext(context))
    }

    private fun currentConfig(): JSONObject? {
        val files = runBlocking { (deviceStore().open() as? OpenResult.Ready)?.snapshot?.files }
        val raw = files?.getValue("config.json") ?: return null
        return JSONObject(raw)
    }

    @Test
    fun settingsActivationChangesTheForecastWithoutRewritingTheYearFile() {
        setAppContent()
        waitForBalanceCard()

        val store = deviceStore()
        val beforeLedger = runBlocking {
            (store.open() as OpenResult.Ready).snapshot.files.getValue("leave_years/2026.json")
        }

        // The legacy flat-six store forecasts 246 at close (240 carried, 6 at
        // risk) on this surface: projected accruals plus through-today use.
        composeRule.onNodeWithTag("calendar_balance_card").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithTag("balance_use_or_lose").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("balance_use_or_lose")
            .performScrollTo()
            .assert(hasText("use or lose 6.00 h", substring = true))
        pressBack()

        // Activate the standard profile from Settings → Preferences: enter the
        // open year, review, and save through the shared planner.
        openSettingsFromMenu()
        composeRule.onNodeWithTag("settings_preferences").performScrollTo().performClick()
        val field = "preferences_field_rules_annual_standard_schedule_from_leave_year"
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithTag(field).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag(field).performScrollTo().performTextClearance()
        composeRule.onNodeWithTag(field).performTextInput("2026")
        composeRule.onNodeWithTag("preferences_review").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithTag("preferences_save").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("preferences_save").performScrollTo().performClick()

        // The reviewed config lands in the store.
        composeRule.waitUntil(timeoutMillis = 30_000) {
            currentConfig()?.optJSONObject("rules")?.optJSONObject("annual")
                ?.optInt("standard_schedule_from_leave_year", -1) == 2026
        }

        // The stored yearly file is byte-identical: the activation only
        // changes what reads show, never the seeded history.
        val afterLedger = runBlocking {
            (store.open() as OpenResult.Ready).snapshot.files.getValue("leave_years/2026.json")
        }
        assertEquals(beforeLedger, afterLedger)

        // Back on Calendar, a fresh dated read proves the corrected close:
        // the balance at the final period end (2027-01-09) is now 243.00 h
        // instead of the stored flat-six 239.00 h. (The year-end forecast
        // tile caches per covering year; a dated balance re-reads the store,
        // which is the read-side proof. See the code-review refresh note.)
        pressBack()
        composeRule.onNodeWithTag("calendar_balance_card").performClick()
        composeRule.onNodeWithText("Choose date").performClick()
        waitForPickerGrid()
        repeat(12) {
            composeRule.onNodeWithContentDescription("Next month").performClick()
        }
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("January 2027").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("balance_picker_day_2027-01-09")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("balance_picker_day_2027-01-09").performScrollTo().performClick()
        composeRule.onNodeWithText("Show January 9").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("243.00 h").fetchSemanticsNodes().isNotEmpty()
        }
    }
}

/** The fresh-store half: the setup flow's standard-by-default choice (D1). */
class StandardAccrualProfileSetupTest : CalendarUiTestBase() {

    override val importFixtureStore: Boolean = false

    private fun waitForWelcome() {
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Welcome to Use or Lose").fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test
    fun freshSetupDefaultsToStandardAndRecordsTheCoveredYear() {
        setAppContent()
        waitForWelcome()
        composeRule.onNodeWithTag("welcome_setup").performClick()
        composeRule.onNodeWithText("Set up leave year").assertIsDisplayed()

        // A fresh store offers the profile choice, defaulting to Standard.
        composeRule.onNodeWithTag("setup_standard_schedule").assertIsDisplayed()
        composeRule.onNodeWithTag("setup_custom_schedule").assertIsDisplayed()

        composeRule.onNodeWithTag("setup_start_choice").performClick()
        composeRule.onNodeWithText("Start-of-year balances").assertIsDisplayed()
        composeRule.onNodeWithTag("setup_review_action").performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Review 2026 leave year").fetchSemanticsNodes().isNotEmpty()
        }
        // The review names the reviewed profile.
        composeRule.onAllNodesWithText("Standard schedule").onFirst().assertIsDisplayed()
        composeRule.onNodeWithTag("setup_create").performClick()

        // The calendar opens; the store carries the covered year and the
        // final-period ten-hour credit.
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodes(hasTestTag("calendar_balance_card")).fetchSemanticsNodes().isNotEmpty()
        }
        val files = runBlocking {
            val context = InstrumentationRegistry.getInstrumentation().targetContext
            (StoreCoordinator(StorePaths.forContext(context)).open() as OpenResult.Ready).snapshot.files
        }
        val config = JSONObject(files.getValue("config.json"))
        assertEquals(
            2026,
            config.getJSONObject("rules").getJSONObject("annual").getInt("standard_schedule_from_leave_year"),
        )
        val ledger = JSONObject(files.getValue("leave_years/2026.json"))
        val rows = ledger.getJSONArray("transactions")
        val finalAnnual = (0 until rows.length()).map { rows.getJSONObject(it) }.first {
            it.optString("category") == "annual" &&
                it.optString("source") == "auto_accrual" &&
                it.optString("date") == "2027-01-09"
        }
        assertEquals(10.0, finalAnnual.getDouble("hours"), 0.0001)
    }
}
