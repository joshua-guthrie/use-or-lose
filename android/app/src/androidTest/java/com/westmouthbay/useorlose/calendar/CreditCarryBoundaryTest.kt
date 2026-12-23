package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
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
 * ACCT-004 (D2) on-device: the credit-hours carry cap at the pay-period
 * boundary, delivered through the real bridge onto the balance screen.
 *
 * The pinned Carryover fixture opens 2026 with 30 credit hours and its first
 * pay period ends Jan 24: Jan 24 still shows 30 with the at-risk warning and
 * Jan 25 shows 24 with the reduction explained once. The settings flow
 * reviews a new cap (confirming the signed before/after values) and a
 * decline leaves every stored byte identical.
 */
class CreditCarryBoundaryTest : CalendarUiTestBase() {

    override fun fixtureAssets(): List<String> = CalendarDeveloperConfig.carryoverFixtureAssets

    override fun fixtureBalanceText(): String = "280.00 h"

    override fun assetPrefix(): String = CalendarDeveloperConfig.CARRYOVER_FIXTURE_PREFIX

    private fun deviceFiles(): Map<String, String> = runBlocking {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val store = StoreCoordinator(StorePaths.forContext(context))
        (store.open() as OpenResult.Ready).snapshot.files
    }

    private fun asset(name: String): String =
        InstrumentationRegistry.getInstrumentation().context.assets
            .open("carryover-2026/$name")
            .bufferedReader(Charsets.UTF_8)
            .use { it.readText() }

    private fun pickBalanceDay(day: String) {
        val label = java.time.LocalDate.parse(day)
            .format(java.time.format.DateTimeFormatter.ofPattern("MMMM d", java.util.Locale.getDefault()))
        composeRule.onNodeWithTag("calendar_balance_card").performClick()
        composeRule.onNodeWithText("Choose date").performClick()
        waitForPickerGrid()
        composeRule.onNodeWithTag("balance_picker_day_$day").performScrollTo().performClick()
        composeRule.onNodeWithText("Show $label").performScrollTo().performClick()
    }

    @Test
    fun balanceShowsAtRiskBeforeTheBoundaryAndTheReductionAfter() {
        setAppContent()
        waitForBalanceCard()
        val source = asset("leave_years/2026.json")

        // Jan 24 is the last day of pay period 1: 30 credit hours remain and
        // six are at risk at the boundary.
        pickBalanceDay("2026-01-24")
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("30.00 h").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("30.00 h").assertIsDisplayed()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithTag("balance_warning").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("at risk", substring = true).performScrollTo().assertIsDisplayed()

        // Jan 25 is the opening of pay period 2: the reduction applies once.
        pressBack()
        pickBalanceDay("2026-01-25")
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("24.00 h").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("24.00 h").assertIsDisplayed()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithTag("balance_warning").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("did not carry", substring = true).performScrollTo().assertIsDisplayed()

        // Reading never rewrites the yearly file.
        assertEquals(source, deviceFiles().getValue("leave_years/2026.json"))
    }

    @Test
    fun settingsReviewConfirmsTheCapAndDeclineLeavesEveryByteIdentical() {
        setAppContent()
        waitForBalanceCard()
        val beforeConfig = asset("config.json")
        val beforeLedger = asset("leave_years/2026.json")

        openSettingsFromMenu()
        composeRule.onNodeWithTag("settings_preferences").performScrollTo().performClick()
        val field = "preferences_field_rules_credit_max_carryover_hours"
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithTag(field).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag(field).performScrollTo().performTextClearance()
        composeRule.onNodeWithTag(field).performTextInput("20")
        composeRule.onNodeWithTag("preferences_review").performScrollTo().performClick()

        // The review confirms the signed before/after values for the save.
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithTag("preferences_save").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Saved override · 24", substring = true).performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithText("Saved override · 20", substring = true).performScrollTo().assertIsDisplayed()

        // Decline: back to the draft, then out of Preferences entirely.
        composeRule.onNodeWithTag("preferences_back_draft").performScrollTo().performClick()
        pressBack()

        val files = deviceFiles()
        assertEquals(beforeConfig, files.getValue("config.json"))
        assertEquals(beforeLedger, files.getValue("leave_years/2026.json"))
        val config = JSONObject(files.getValue("config.json"))
        assertEquals(
            24.0,
            config.getJSONObject("rules").getJSONObject("credit").getDouble("max_carryover_hours"),
            0.0,
        )
    }
}
