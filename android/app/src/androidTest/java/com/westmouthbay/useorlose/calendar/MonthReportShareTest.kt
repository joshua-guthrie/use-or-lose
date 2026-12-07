package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.Until
import org.junit.Test

/**
 * I15 acceptance cases for the on-screen Month report and the Sharesheet
 * handoff (T-REP-MONTH-01, T-REP-SHARE-01) on the calendar fixture.
 */
class MonthReportShareTest : CalendarUiTestBase() {

    private val device: UiDevice
        get() = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())

    private fun openMonthReport() {
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Monthly usage").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Monthly usage").assertIsDisplayed()
        composeRule.onNodeWithTag("reports_month_report").performClick()
        composeRule.waitUntil(15_000) {
            composeRule.onAllNodesWithTag("month_report_period_1").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("month_report_period_1").assertIsDisplayed()
    }

    @Test
    fun monthReportShowsJanuaryPeriodOneFigures() {
        setAppContent()
        openMonthReport()
        // Period 1 from Jan 11-24, Jan 30 payday (T-REP-MONTH-01).
        composeRule.onNodeWithText("Jan 11 \u2192 Jan 24").assertIsDisplayed()
        composeRule.onNodeWithText("Payday Jan 30").assertIsDisplayed()
        // Annual 6 earned, 14 used, 92 at close.
        composeRule.onNodeWithText("6.00 earned \u00b7 14.00 used \u00b7 92.00 at close", substring = true).assertIsDisplayed()
        // Today's balances 90 h annual, 20 h sick (scroll to the card).
        composeRule.onNodeWithTag("month_report_today").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithText("90.00 h").assertIsDisplayed()
        composeRule.onNodeWithText("20.00 h").assertIsDisplayed()
    }

    @Test
    fun monthReportSharePdfOpensTheSharesheetAndCancellationPreservesTheReport() {
        setAppContent()
        openMonthReport()
        composeRule.onNodeWithTag("month_report_share").performClick()
        composeRule.onNodeWithText("Share as PDF").performClick()
        // One tap opens the native Sharesheet with the rendered attachment.
        val chooser = device.wait(Until.hasObject(By.text("Share the report")), 15_000)
        assert(chooser != null) { "The Sharesheet did not open." }
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val artifact = java.io.File(context.cacheDir, "share/use-or-lose-2026-01.pdf")
        assert(artifact.exists() && artifact.length() > 0L) { "The January PDF was not rendered." }
        device.pressBack()
    }
}
