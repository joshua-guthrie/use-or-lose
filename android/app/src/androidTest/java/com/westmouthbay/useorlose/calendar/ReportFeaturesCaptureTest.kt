package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipeUp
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
        // The RAM-constrained emulator composites the Python-rendered sheet a
        // beat after the semantics node exists; give it time before the first
        // screenshot so the top of the sheet is not captured blank.
        Thread.sleep(2_000)
        capture("pay-period-report")
        // Scroll the sheet to its bottom so the totals row is evidenced too
        // (the whole year + the Totals row live in the one landscape sheet).
        composeRule.onNodeWithTag("pay_period_png").performTouchInput {
            repeat(12) { swipeUp() }
        }
        composeRule.waitForIdle()
        Thread.sleep(1_000)
        capture("pay-period-report-totals")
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
        composeRule.onNodeWithTag("report_monthly_png").performScrollTo()
        composeRule.waitForIdle()
        composeRule.onNodeWithTag("report_share").assertIsDisplayed()
        capture("heatmap-monthly")
        // Scroll the grid down to its bottom so the 4-swatch 0-12 h legend is
        // captured too. The monthly grid is one tall image, so instead of
        // swiping inside it (its center is off-screen), scroll to the table
        // row that sits right below it — that lands the viewport on the legend.
        composeRule.onNodeWithTag("heatmap_maximum").performScrollTo().assertIsDisplayed()
        composeRule.waitForIdle()
        Thread.sleep(1_000)
        capture("heatmap-monthly-legend")
    }
}
