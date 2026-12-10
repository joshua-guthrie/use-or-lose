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
 * Issue #62: the seasonality table used to read the fixed "month" label
 * field, so selecting the Weekday (day-of-week) or Pay period grouping
 * crashed the app. This test walks every grouping and pins that each one
 * renders its rows with the grouping's own label.
 */
class SeasonalityReportTest : CalendarUiTestBase() {

    private fun openSeasonality() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Month report").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("reports_seasonality").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("seasonality_row_0").fetchSemanticsNodes().isNotEmpty()
        }
    }

    private fun selectGrouping(option: String, expectedLabel: String) {
        composeRule.onNodeWithTag("seasonality_grouping").performClick()
        composeRule.onNodeWithText(option).performClick()
        // The old rows stay on screen while the new result loads; wait for
        // the new grouping's own label to appear.
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText(expectedLabel).fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test
    fun everyGroupingRendersItsRowsWithoutCrashing() {
        openSeasonality()
        // Default month grouping shows month labels (the row may sit below
        // the chart fold; scroll it into view).
        composeRule.onNodeWithText("Jan 2026").performScrollTo().assertIsDisplayed()

        selectGrouping("Weekday", "Monday")
        composeRule.onNodeWithText("Monday").performScrollTo().assertIsDisplayed()

        selectGrouping("Pay period", "1")
        composeRule.onNodeWithText("1").performScrollTo().assertIsDisplayed()

        // And back to month still works.
        selectGrouping("Month", "Jan 2026")
        composeRule.onNodeWithText("Jan 2026").performScrollTo().assertIsDisplayed()
    }
}
