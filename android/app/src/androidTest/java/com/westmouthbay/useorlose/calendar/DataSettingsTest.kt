package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * I18 Phase 1 acceptance: the Data check (T-DATA-VALIDATE-01), Help and
 * about (T-HELP-01), and the calendar-display preferences persistence
 * (T-PREF-CAL-01 core).
 */
class DataSettingsTest : CalendarUiTestBase() {

    @Test
    fun dataCheckReportsTheValidFixtureAndWritesNothing() {
        val coordinator = com.westmouthbay.useorlose.storage.StoreCoordinator(
            com.westmouthbay.useorlose.storage.StorePaths.forContext(
                InstrumentationRegistry.getInstrumentation().targetContext,
            ),
        )
        val before = kotlinx.coroutines.runBlocking {
            com.westmouthbay.useorlose.storage.StoreDigest.treeOfStrings(
                (coordinator.open() as com.westmouthbay.useorlose.storage.OpenResult.Ready).snapshot.files,
            )
        }
        setAppContent()
        waitForBalanceCard()
        openSettingsFromMenu()
        composeRule.onNodeWithText("Leave-year maintenance").assertIsDisplayed()
        composeRule.onNodeWithTag("settings_data_check").performScrollTo().performClick()
        composeRule.onNodeWithTag("data_check_run").performScrollTo().performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("data_check_ok").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("data_check_ok").assertIsDisplayed()
        val after = kotlinx.coroutines.runBlocking {
            com.westmouthbay.useorlose.storage.StoreDigest.treeOfStrings(
                (coordinator.open() as com.westmouthbay.useorlose.storage.OpenResult.Ready).snapshot.files,
            )
        }
        assertTrue(before == after)
    }

    @Test
    fun helpOffersTheOnlineUserManual() {
        setAppContent()
        waitForBalanceCard()
        openSettingsFromMenu()
        composeRule.onNodeWithText("Leave-year maintenance").assertIsDisplayed()
        composeRule.onNodeWithTag("settings_help").performScrollTo().performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("help_manual").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("help_manual").assertIsDisplayed()
        composeRule.onNodeWithText("Open the user manual").assertIsDisplayed()
        composeRule.onNodeWithText(
            "When Android cloud backup is enabled, Android can back up your leave records; " +
                "to manage backup, open your device’s Settings and search for Backup.",
        ).performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("help_back").performClick()
        composeRule.onNodeWithText("Leave-year maintenance").performScrollTo().assertIsDisplayed()
    }

    @Test
    fun displayPreferencesPersistAcrossReopen() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val prefsFile = File(context.filesDir, "useorlose_prefs.json")
        prefsFile.delete()
        setAppContent()
        waitForBalanceCard()
        openSettingsFromMenu()
        composeRule.onNodeWithText("Leave-year maintenance").assertIsDisplayed()
        composeRule.onNodeWithTag("settings_preferences").performScrollTo().performClick()
        // Toggle the holidays flag off, then review. The review action
        // persists the display settings immediately (the accounting review
        // itself shows no changes and has no save button for display-only
        // edits since the CR-M02 review flow landed).
        composeRule.onNodeWithTag("preferences_show_holidays").performScrollTo().performClick()
        composeRule.onNodeWithTag("preferences_review").performScrollTo().performClick()
        composeRule.waitUntil(20_000) {
            prefsFile.exists() && prefsFile.readText(Charsets.UTF_8).contains("\"show_holidays\":false")
        }
        val text = prefsFile.readText(Charsets.UTF_8)
        assertTrue(text.contains("\"show_holidays\":false"))
        assertTrue(text.contains("\"reminder_thresholds\""))
    }
}
