package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipeLeft
import androidx.compose.ui.test.swipeUp
import org.junit.Test

/**
 * Evidence captures for the issue #82 report-table loop: each plotted report
 * renders its fixed chart with a real table in the scrollable sub-panel. Each
 * test renders from the pinned fixture and frozen clock, then saves a PNG
 * under the app files dir (`qa/I82/`) for `adb pull` and the image-agent
 * review.
 */
class ReportTableCaptureTest : CalendarUiTestBase() {

    override fun captureDirectory(): String = "qa/I82"

    private fun openReports() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Month report").fetchSemanticsNodes().isNotEmpty()
        }
    }

    private fun openAndWait(reportTag: String) {
        composeRule.onNodeWithTag(reportTag).performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("report_png").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.waitForIdle()
    }

    @Test
    fun captureBalanceReportTable() {
        openReports()
        openAndWait("reports_balance")
        capture("reports-balance")
    }

    @Test
    fun captureSeasonalityReportTable() {
        openReports()
        openAndWait("reports_seasonality")
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("seasonality_row_0").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.waitForIdle()
        capture("reports-seasonality")
    }

    @Test
    fun captureHeatmapSingleGraphic() {
        // Issue #108: the heatmap has no table anymore - the capture records
        // the single monthly-grid chart on its own.
        openReports()
        openAndWait("reports_heatmap")
        capture("reports-heatmap")
    }

    @Test
    fun captureCumulativeReportTable() {
        openReports()
        openAndWait("reports_cumulative")
        capture("reports-cumulative")
    }

    @Test
    fun captureSeasonalityScrolledTableChartStaysFixed() {
        openReports()
        openAndWait("reports_seasonality")
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("seasonality_row_0").fetchSemanticsNodes().isNotEmpty()
        }
        // Scroll the table sub-panel up (down the rows); the chart above it
        // must stay put, so it remains displayed afterward.
        composeRule.onNodeWithTag("seasonality_row_0").performTouchInput {
            swipeUp()
            swipeUp()
        }
        composeRule.waitForIdle()
        composeRule.onNodeWithTag("report_png").assertIsDisplayed()
        capture("reports-seasonality-scrolled")
    }

    @Test
    fun captureSeasonalityPayPeriodLastColumn() {
        openReports()
        openAndWait("reports_seasonality")
        // Switch to Pay period grouping: six columns, the table scrolls
        // horizontally and shows a scrollbar.
        composeRule.onNodeWithTag("seasonality_grouping").performClick()
        composeRule.onNodeWithText("Pay period").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Start Date").fetchSemanticsNodes().isNotEmpty()
        }
        // Swipe the table left to scroll it to the last column (header and
        // body scroll together), then verify the last header is on screen.
        composeRule.onNodeWithTag("seasonality_row_0").performTouchInput {
            repeat(5) { swipeLeft() }
        }
        composeRule.waitForIdle()
        composeRule.onNodeWithText("Full Leave Year").assertIsDisplayed()
        capture("reports-seasonality-pay-period-scrolled")
    }

    @Test
    fun captureSeasonalityPayPeriodMidScroll() {
        openReports()
        openAndWait("reports_seasonality")
        composeRule.onNodeWithTag("seasonality_grouping").performClick()
        composeRule.onNodeWithText("Pay period").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Start Date").fetchSemanticsNodes().isNotEmpty()
        }
        // A partial leftward swipe (about half the visible width, slow so the
        // scroll stops where the finger stops) leaves the label/date columns
        // clipped at the left edge but still single-line.
        composeRule.onNodeWithTag("seasonality_row_0").performTouchInput {
            val w = visibleSize.width
            swipeLeft(startX = w * 0.85f, endX = w * 0.35f, durationMillis = 500)
        }
        composeRule.waitForIdle()
        capture("reports-seasonality-pay-period-mid-scroll")
    }
}
