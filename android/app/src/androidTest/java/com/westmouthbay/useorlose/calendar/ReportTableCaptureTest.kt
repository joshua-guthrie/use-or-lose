package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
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
    fun captureHeatmapReportTable() {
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
}
