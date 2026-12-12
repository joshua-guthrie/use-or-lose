package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipeUp
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Device evidence for issue #83 (pay-period report) and issue #108 (the
 * heatmap's single monthly graphic). Each test renders from the pinned
 * fixture and frozen clock and saves a PNG under `qa/I46-83-85/` for
 * `adb pull`.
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
    fun payPeriodReportPinchZoomsTheSheet() {
        // Issue #105: a real two-pointer pinch-out on the sheet zooms it in;
        // the capture evidences the zoomed table, and Back still leaves the
        // report (the pinch does not trap navigation).
        androidx.test.uiautomator.UiDevice
            .getInstance(androidx.test.platform.app.InstrumentationRegistry.getInstrumentation())
            .setOrientationLeft()
        openReports()
        composeRule.onNodeWithTag("reports_pay_period").performScrollTo().performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("pay_period_png").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.waitForIdle()
        Thread.sleep(2_000)
        composeRule.onNodeWithTag("pay_period_png").performTouchInput {
            // Two-pointer pinch-out built from the low-level primitives:
            // each pointer moves from 60 px inside the center to 320 px
            // outside it while the other mirrors it.
            val centerOfNode = center
            val half = 60f
            down(0, centerOfNode - androidx.compose.ui.geometry.Offset(half, 0f))
            down(1, centerOfNode + androidx.compose.ui.geometry.Offset(half, 0f))
            repeat(12) { step ->
                val progress = (step + 1) / 12f
                val spread = half + 320f * progress
                moveTo(0, centerOfNode - androidx.compose.ui.geometry.Offset(spread, 0f))
                moveTo(1, centerOfNode + androidx.compose.ui.geometry.Offset(spread, 0f))
                advanceEventTime(32)
            }
            up(0)
            up(1)
        }
        composeRule.waitForIdle()
        Thread.sleep(1_500)
        capture("pay-period-zoomed")
        val device = androidx.test.uiautomator.UiDevice
            .getInstance(androidx.test.platform.app.InstrumentationRegistry.getInstrumentation())
        device.pressBack()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Month report").fetchSemanticsNodes().isNotEmpty()
        }
        device.setOrientationNatural()
    }

    @Test
    fun heatmapShowsOnlyTheMonthlyGrid() {
        // Issue #108: the heatmap report shows a single chart, the monthly
        // 3x4 grid (the #85 design). The old year strip, the summary table,
        // the caption and the Year/Month toggle are all gone. The pay-period
        // test locks the device to landscape; the heatmap is a portrait
        // screen (tall monthly grid), so reset to the natural orientation
        // first so the whole grid fits instead of being stretched off the
        // bottom of a landscape pane.
        androidx.test.uiautomator.UiDevice
            .getInstance(androidx.test.platform.app.InstrumentationRegistry.getInstrumentation())
            .setOrientationNatural()
        openReports()
        composeRule.onNodeWithTag("reports_heatmap").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("report_png").fetchSemanticsNodes().isNotEmpty()
        }
        // The single chart is displayed (non-zero bounds, not just node
        // existence) and it is the only graphic on the screen.
        composeRule.onNodeWithTag("report_png").assertIsDisplayed()
        composeRule.onNodeWithTag("report_share").assertIsDisplayed()
        // No second monthly PNG slot, no summary table, no caption, no
        // Year/Month view toggle.
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("report_monthly_png").fetchSemanticsNodes().isEmpty()
        }
        assertTrue(
            "The #85 second-PNG slot is still rendered.",
            composeRule.onAllNodesWithTag("report_monthly_png").fetchSemanticsNodes().isEmpty(),
        )
        assertTrue(
            "The summary table is still rendered.",
            composeRule.onAllNodesWithTag("heatmap_maximum").fetchSemanticsNodes().isEmpty() &&
                composeRule.onAllNodesWithTag("heatmap_cell_count").fetchSemanticsNodes().isEmpty(),
        )
        assertTrue(
            "The Year/Month view toggle is still rendered.",
            composeRule.onAllNodesWithTag("heatmap_view").fetchSemanticsNodes().isEmpty(),
        )
        // The category chip stays.
        composeRule.onNodeWithTag("heatmap_filter").assertIsDisplayed()
        composeRule.waitForIdle()
        Thread.sleep(2_000)
        capture("heatmap-monthly")
        // Issue #108 layout: the graphic lives in the scrollable panel, so
        // scroll to its bottom edge to evidence the 4-swatch 0-12 h legend.
        composeRule.onNodeWithTag("report_png").performTouchInput {
            repeat(10) { swipeUp() }
        }
        composeRule.waitForIdle()
        Thread.sleep(1_500)
        capture("heatmap-monthly-legend")
    }
}
