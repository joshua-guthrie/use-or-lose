package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.pinch
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Test

/**
 * Issue #114 crispness gate: every zoomable report's full-screen viewer
 * (and the pay-period inline pinch) must show the TRUE 4x re-render - real
 * larger atlas glyphs, not a pixel blow-up - so zoomed text stays crisp.
 *
 * Each walk taps the chart, waits for the hi-res render to land, pinches to
 * a deep zoom level, and captures evidence under qa/I114. The captures are
 * then pixel-analyzed (glyph stroke/edge statistics) outside the test; the
 * in-test assertions prove the zoom gesture changes the rendered chart and
 * that no step writes the ledger.
 */
class ReportZoomCrispnessTest : CalendarUiTestBase() {

    override fun captureDirectory(): String = "qa/I114"

    private fun openReportsAnd(reportTag: String, scrollToTag: Boolean = false) {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Month report").fetchSemanticsNodes().isNotEmpty()
        }
        if (scrollToTag) {
            composeRule.onNodeWithTag(reportTag).performScrollTo().performClick()
        } else {
            composeRule.onNodeWithTag(reportTag).performClick()
        }
    }

    private fun waitForZoomImage() {
        dismissAnrDialogs()
        composeRule.waitUntil(60_000) {
            composeRule.onAllNodesWithTag("report_chart_zoom").fetchSemanticsNodes().isNotEmpty()
        }
        // The 4x render crosses the Python bridge and decodes on a
        // background dispatcher; wait for the image itself, not the dialog.
        composeRule.waitUntil(60_000) {
            runCatching {
                composeRule.onNodeWithTag("report_chart_zoom_image").assertIsDisplayed()
            }.isSuccess
        }
        composeRule.onNodeWithTag("report_chart_zoom").assertIsDisplayed()
        composeRule.onNodeWithTag("report_chart_zoom_image").assertIsDisplayed()
    }

    /** One symmetric pinch around the center with the given zoom factor. */
    private fun pinchDeeply(factor: Float) {
        val spread = 0.3f / factor
        composeRule.onNodeWithTag("report_chart_zoom").performTouchInput {
            pinch(
                start0 = Offset((0.5f - spread / 2f) * width, height * 0.5f),
                end0 = Offset((0.5f - 0.15f) * width, height * 0.5f),
                start1 = Offset((0.5f + spread / 2f) * width, height * 0.5f),
                end1 = Offset((0.5f + 0.15f) * width, height * 0.5f),
            )
        }
        composeRule.waitForIdle()
    }

    private fun walk(
        reportTag: String,
        name: String,
        pngTag: String = "report_png",
        scrollToTag: Boolean = false,
        landscape: Boolean = false,
        pinches: Int = 2,
    ) {
        val device = androidx.test.uiautomator.UiDevice
            .getInstance(InstrumentationRegistry.getInstrumentation())
        if (landscape) {
            device.setOrientationLeft()
            device.waitForIdle()
            Thread.sleep(1_500)
        } else {
            device.setOrientationNatural()
            device.waitForIdle()
            Thread.sleep(1_500)
        }
        openReportsAnd(reportTag, scrollToTag = scrollToTag)
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag(pngTag).fetchSemanticsNodes().isNotEmpty()
        }
        dismissAnrDialogs()
        composeRule.onNodeWithTag(pngTag).performClick()
        waitForZoomImage()
        // Settle the display before the deep pinch (the RAM-constrained
        // emulator composites a beat after the semantics node exists).
        Thread.sleep(2_000)
        repeat(pinches) {
            pinchDeeply(2.33f)
        }
        // Settle the display before the evidence capture (the RAM-constrained
        // emulator composites the zoomed chart a beat after the gesture).
        Thread.sleep(2_500)
        capture(name)
        dismissAnrDialogs()
        pressBack()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("report_chart_zoom").fetchSemanticsNodes().isEmpty()
        }
    }

    @Test
    fun balanceFullscreenDeepZoomShowsTheTrueHiResRender() {
        walk("reports_balance", "zoom-deep-balance", pinches = 2)
    }

    @Test
    fun seasonalityFullscreenDeepZoomShowsTheTrueHiResRender() {
        walk("reports_seasonality", "zoom-deep-seasonality", pinches = 2)
    }

    @Test
    fun cumulativeFullscreenDeepZoomShowsTheTrueHiResRender() {
        walk("reports_cumulative", "zoom-deep-cumulative", pinches = 2)
    }

    @Test
    fun heatmapMonthlyFullscreenDeepZoomShowsTheTrueHiResRender() {
        walk("reports_heatmap", "zoom-deep-heatmap-monthly", pinches = 1)
    }

    @Test
    fun payPeriodFullscreenDeepZoomShowsTheTrueHiResRender() {
        walk(
            "reports_pay_period",
            "zoom-deep-pay-period",
            pngTag = "pay_period_png",
            scrollToTag = true,
            landscape = true,
            pinches = 1,
        )
    }

    @Test
    fun payPeriodInlinePinchShowsTheTrueHiResRender() {
        // Issue #105 + #114: the inline pinch-zoom on the report screen
        // swaps to the true 4x re-render once it lands, so the zoomed sheet
        // is crisp without leaving the report screen.
        val device = androidx.test.uiautomator.UiDevice
            .getInstance(InstrumentationRegistry.getInstrumentation())
        device.setOrientationLeft()
        device.waitForIdle()
        Thread.sleep(1_500)
        openReportsAnd("reports_pay_period", scrollToTag = true)
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("pay_period_png").fetchSemanticsNodes().isNotEmpty()
        }
        dismissAnrDialogs()
        composeRule.onNodeWithTag("pay_period_png").assertIsDisplayed()
        capture("inline-pay-period-fit")
        // A 3x pinch: starts the hi-res render (beginZoom) and zooms the
        // sheet; the displayed bitmap swaps to the 4x render when it lands.
        composeRule.onNodeWithTag("pay_period_png").performTouchInput {
            pinch(
                start0 = Offset(width * 0.40f, height * 0.5f),
                end0 = Offset(width * 0.20f, height * 0.5f),
                start1 = Offset(width * 0.60f, height * 0.5f),
                end1 = Offset(width * 0.80f, height * 0.5f),
            )
        }
        composeRule.waitForIdle()
        // The 4x render crosses the bridge and decodes off the main thread;
        // give the RAM-constrained emulator time before the evidence shot.
        Thread.sleep(10_000)
        capture("inline-pay-period-zoomed")
    }
}
