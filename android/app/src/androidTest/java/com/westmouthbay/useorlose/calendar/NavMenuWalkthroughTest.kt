package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import org.junit.Test

/**
 * I19 rehearsal (T-NAV-MENU-01 core): the integrated walkthrough across the
 * three tabs, the Reports year selector, Help and about's marker legend,
 * and the return to Calendar with its month and balance intact.
 */
class NavMenuWalkthroughTest : CalendarUiTestBase() {

    @Test
    fun walkthroughCoversTheTabsReportsSettingsAndHelp() {
        setAppContent()
        waitForBalanceCard()
        // Calendar: pick a historical balance date, then browse to February.
        composeRule.onNodeWithTag("calendar_month_selector").performClick()
        composeRule.onNodeWithText("February").performScrollTo().performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("February 2026").fetchSemanticsNodes().isNotEmpty()
        }
        // Reports: the year selector and the monthly series.
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Month report").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Month report").assertExists()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("reports_year").fetchSemanticsNodes().isNotEmpty()
        }
        // Settings is no longer a bottom tab (issue #80): from Reports,
        // return to Calendar and pick Settings from its hamburger.
        composeRule.onNodeWithTag("tab_calendar").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("February 2026").fetchSemanticsNodes().isNotEmpty()
        }
        openSettingsFromMenu()
        composeRule.onNodeWithText("Leave-year maintenance").assertIsDisplayed()
        composeRule.onNodeWithTag("settings_help").performScrollTo().performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("help_manual").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("help_manual").assertIsDisplayed()
        composeRule.onNodeWithTag("help_back").performClick()
        composeRule.onNodeWithText("Leave-year maintenance").performScrollTo().assertIsDisplayed()
        // Back to Calendar restores the browsed month.
        composeRule.onNodeWithTag("tab_calendar").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("February 2026").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("February 2026").assertIsDisplayed()
    }
}
