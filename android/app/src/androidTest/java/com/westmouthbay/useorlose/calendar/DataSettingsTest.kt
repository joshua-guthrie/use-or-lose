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
        composeRule.onNodeWithTag("tab_settings").performClick()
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
    fun helpShowsTheMarkersAndAbout() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_settings").performClick()
        composeRule.onNodeWithText("Leave-year maintenance").assertIsDisplayed()
        composeRule.onNodeWithTag("settings_help").performScrollTo().performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("help_markers").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("help_markers").assertIsDisplayed()
        composeRule.onNodeWithText("Use or Lose tracks federal leave", substring = true)
            .performScrollTo().assertExists()
        composeRule.onNodeWithTag("help_website").performScrollTo().assertExists()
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
        composeRule.onNodeWithTag("tab_settings").performClick()
        composeRule.onNodeWithText("Leave-year maintenance").assertIsDisplayed()
        composeRule.onNodeWithTag("settings_preferences").performScrollTo().performClick()
        // Toggle the holidays flag off and save.
        composeRule.onNodeWithTag("preferences_show_holidays").performScrollTo().performClick()
        composeRule.onNodeWithTag("preferences_save").performScrollTo().performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("tab_settings").fetchSemanticsNodes().isNotEmpty()
        }
        val text = prefsFile.readText(Charsets.UTF_8)
        assertTrue(text.contains("\"show_holidays\":false"))
        assertTrue(text.contains("\"reminder_thresholds\""))
    }
}
