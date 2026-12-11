package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import org.junit.Test

/**
 * Issue #81: the Calendar and Reports bottom tabs always take the user
 * back to that section's main page.
 *
 * From any sub-screen — a specific report, a day screen, the balance date
 * picker — a tab tap must land on the section's main page. A tap while the
 * main page is already showing is a true no-op. The cross-tab case (report
 * sub-screen → Calendar → Reports) must land on the lists too, proving the
 * tap never restores the old sub-screen stack.
 */
class TabRetapResetTest : CalendarUiTestBase() {

    override fun captureDirectory(): String = "qa/I81"

    private fun openMonthReport() {
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("reports_year").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("reports_month_report").performScrollTo().performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("month_report_back").fetchSemanticsNodes().isNotEmpty()
        }
    }

    /** The main Reports list: the year selector is back and the sub-screen chrome is gone. */
    private fun assertReportsListShowing() {
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("reports_year").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("reports_year").assertIsDisplayed()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("month_report_back").fetchSemanticsNodes().isEmpty()
        }
        composeRule.onNodeWithTag("tab_reports").assertIsSelected()
    }

    /** The main Calendar: the balance card, month selector and Calendar tab selection. */
    private fun assertMainCalendarShowing() {
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("As of today \u00b7 Jan 16, 2026")
                .fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("As of today \u00b7 Jan 16, 2026").assertIsDisplayed()
        composeRule.onNodeWithTag("calendar_month_selector").assertIsDisplayed()
        composeRule.onNodeWithTag("tab_calendar").assertIsSelected()
    }

    @Test
    fun reportsTabFromASpecificReportReturnsToTheMainReportsList() {
        setAppContent()
        waitForBalanceCard()
        openMonthReport()
        composeRule.onNodeWithTag("month_report_back").assertIsDisplayed()
        // Issue #81: re-tapping the Reports tab lands on the main list.
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitForIdle()
        capture("reports-retap-from-month-report")
        assertReportsListShowing()
    }

    @Test
    fun calendarTabFromADayScreenReturnsToTheMainCalendar() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_day_2026-01-16").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Edit day").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Edit day").assertIsDisplayed()
        // The day screen keeps the Calendar tab highlighted (issue #80).
        composeRule.onNodeWithTag("tab_calendar").assertIsSelected()
        // Issue #81: re-tapping the Calendar tab lands on the main Calendar.
        composeRule.onNodeWithTag("tab_calendar").performClick()
        composeRule.waitForIdle()
        capture("calendar-retap-from-day-screen")
        assertMainCalendarShowing()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Edit day").fetchSemanticsNodes().isEmpty()
        }
    }

    @Test
    fun calendarTabFromTheBalanceDatePickerReturnsToTheMainCalendar() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_balance_card").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Balances & date").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Choose date").performClick()
        waitForPickerGrid()
        composeRule.onNodeWithText("Balance date").assertIsDisplayed()
        // Issue #81: the Calendar tab returns from the picker to the main
        // Calendar in one tap, without stopping at Balances on the way.
        composeRule.onNodeWithTag("tab_calendar").performClick()
        composeRule.waitForIdle()
        capture("calendar-retap-from-balance-date-picker")
        assertMainCalendarShowing()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Balance date").fetchSemanticsNodes().isEmpty()
        }
    }

    @Test
    fun fromAReportSubScreenTheTabsLandOnTheirMainPagesInEitherOrder() {
        setAppContent()
        waitForBalanceCard()
        openMonthReport()
        // Reports sub-screen → Calendar main page.
        composeRule.onNodeWithTag("tab_calendar").performClick()
        composeRule.waitForIdle()
        assertMainCalendarShowing()
        // And back to Reports lands on the list, not the old sub-screen.
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitForIdle()
        capture("cross-tab-reports-retap-after-calendar")
        assertReportsListShowing()
    }

    @Test
    fun tappingTheTabOfTheMainPageAlreadyShowingIsANoOp() {
        setAppContent()
        waitForBalanceCard()
        // Calendar is already the main page; a re-tap changes nothing.
        composeRule.onNodeWithTag("tab_calendar").performClick()
        composeRule.waitForIdle()
        assertMainCalendarShowing()
        // Same for the Reports list once it is open.
        composeRule.onNodeWithTag("tab_reports").performClick()
        assertReportsListShowing()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitForIdle()
        capture("reports-tab-noop-on-main-list")
        assertReportsListShowing()
    }
}
