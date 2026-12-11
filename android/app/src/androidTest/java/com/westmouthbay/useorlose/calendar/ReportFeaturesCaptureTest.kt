package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import org.junit.Test

/**
 * Device evidence for issue #83 (pay-period report) and issue #85 (monthly
 * heatmap). Each test renders from the pinned fixture and frozen clock and
 * saves a PNG under `qa/I46-83-85/` for `adb pull`.
 */
class ReportFeaturesCaptureTest : CalendarUiTestBase() {

    override fun captureDirectory(): String = "qa/I46-83-85"

    private fun openReports() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Month report").fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test
    fun payPeriodReportOpensAndRenders() {
        // Lock to landscape first so the screen's own landscape request is a
        // no-op (a mid-test orientation change would recreate the activity and
        // drop the compose hierarchy).
        androidx.test.uiautomator.UiDevice
            .getInstance(androidx.test.platform.app.InstrumentationRegistry.getInstrumentation())
            .setOrientationLeft()
        openReports()
        composeRule.onNodeWithTag("reports_pay_period").performScrollTo().performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("pay_period_png").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("pay_period_back").assertIsDisplayed()
        composeRule.onNodeWithTag("pay_period_share").assertIsDisplayed()
        composeRule.waitForIdle()
        capture("pay-period-report")
    }

    @Test
    fun heatmapShowsYearStripAndMonthlyGrid() {
        openReports()
        composeRule.onNodeWithTag("reports_heatmap").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("report_png").fetchSemanticsNodes().isNotEmpty()
        }
        // The monthly 3x4 grid renders below the year strip (issue #85).
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("report_monthly_png").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("report_monthly_png").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("report_share").assertIsDisplayed()
        composeRule.waitForIdle()
        capture("heatmap-monthly")
    }
}
