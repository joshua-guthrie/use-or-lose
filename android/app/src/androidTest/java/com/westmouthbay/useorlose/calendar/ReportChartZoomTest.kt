package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.toPixelMap
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.pinch
import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.storage.StorePaths
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.security.MessageDigest

/**
 * Issue #101: touching a report chart opens the full-screen pinch-zoom
 * viewer (fit by default, aspect preserved), the OS back button returns to
 * the report screen, and the viewer has no controls. The Row 8
 * tap-to-entries behavior the charts used to have is replaced by this zoom;
 * the walks still hash the ledger before/after to prove no step writes.
 */
class ReportChartZoomTest : CalendarUiTestBase() {

    override fun captureDirectory(): String = "qa/I101"

    /** SHA-256 over the store's ledger files, to prove taps never write. */
    private fun ledgerHash(): String {
        val root = StorePaths.forContext(InstrumentationRegistry.getInstrumentation().targetContext)
        val digest = MessageDigest.getInstance("SHA-256")
        val files = (root.listFiles() ?: emptyArray())
            .filter { it.name == "config.json" || it.name == "leave_years" }
            .flatMap { top ->
                if (top.isDirectory) top.walkTopDown().filter { it.isFile }.toList() else listOf(top)
            }
            .sortedBy { it.absolutePath }
        files.forEach { file ->
            digest.update(file.absolutePath.toByteArray())
            digest.update(file.readBytes())
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }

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

    private fun waitForZoomViewer() {
        dismissAnrDialogs()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("report_chart_zoom").fetchSemanticsNodes().isNotEmpty()
        }
        // The dialog can open while the display is still settling (the
        // pay-period landscape walk rotates the device first), so wait for
        // the image to actually display instead of asserting instantly.
        composeRule.waitUntil(20_000) {
            runCatching {
                composeRule.onNodeWithTag("report_chart_zoom_image").assertIsDisplayed()
            }.isSuccess
        }
        composeRule.onNodeWithTag("report_chart_zoom").assertIsDisplayed()
        composeRule.onNodeWithTag("report_chart_zoom_image").assertIsDisplayed()
    }

    private fun waitForZoomViewerGone() {
        dismissAnrDialogs()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("report_chart_zoom").fetchSemanticsNodes().isEmpty()
        }
    }

    private fun pixelBuffer(image: ImageBitmap): IntArray {
        val map = image.toPixelMap()
        return map.buffer.copyOf(map.width * map.height)
    }

    @Test
    fun balanceChartTapOpensTheZoomViewerAndBackReturnsToTheReport() {
        // Portrait for the evidence captures, whatever order the runner
        // picks (the pay-period walk leaves the device landscape).
        val device = androidx.test.uiautomator.UiDevice
            .getInstance(InstrumentationRegistry.getInstrumentation())
        device.setOrientationNatural()
        device.waitForIdle()
        Thread.sleep(1_500)
        val before = ledgerHash()
        openReportsAnd("reports_balance")
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("report_png").fetchSemanticsNodes().isNotEmpty()
        }
        dismissAnrDialogs()
        composeRule.onNodeWithTag("report_png").performClick()
        waitForZoomViewer()
        // Issue #101: the viewer has no controls of its own - nothing
        // inside it carries a click action (no back arrow, no share, no
        // Row 8 entries screen).
        assertTrue(
            composeRule.onAllNodes(hasTestTag("report_chart_zoom") and hasClickAction())
                .fetchSemanticsNodes().isEmpty(),
        )
        capture("zoom-fit-balance")
        // The OS back button returns to the normal report screen.
        dismissAnrDialogs()
        pressBack()
        waitForZoomViewerGone()
        composeRule.onNodeWithTag("report_png").assertIsDisplayed()
        assertEquals(before, ledgerHash())
    }

    @Test
    fun pinchZoomScalesTheChartAndBackStillReturns() {
        // Portrait for the evidence captures, whatever order the runner
        // picks (the pay-period walk leaves the device landscape).
        val device = androidx.test.uiautomator.UiDevice
            .getInstance(InstrumentationRegistry.getInstrumentation())
        device.setOrientationNatural()
        device.waitForIdle()
        Thread.sleep(1_500)
        val before = ledgerHash()
        openReportsAnd("reports_balance")
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("report_png").fetchSemanticsNodes().isNotEmpty()
        }
        dismissAnrDialogs()
        composeRule.onNodeWithTag("report_png").performClick()
        waitForZoomViewer()
        composeRule.waitForIdle()
        // The RAM-constrained emulator composites the chart a beat after the
        // semantics node exists; settle before the before-pinch capture.
        Thread.sleep(2_000)
        val fitted = pixelBuffer(composeRule.onNodeWithTag("report_chart_zoom").captureToImage())
        composeRule.onNodeWithTag("report_chart_zoom").performTouchInput {
            pinch(
                start0 = Offset(width * 0.35f, height * 0.5f),
                end0 = Offset(width * 0.15f, height * 0.5f),
                start1 = Offset(width * 0.65f, height * 0.5f),
                end1 = Offset(width * 0.85f, height * 0.5f),
            )
        }
        composeRule.waitForIdle()
        Thread.sleep(1_000)
        val zoomed = pixelBuffer(composeRule.onNodeWithTag("report_chart_zoom").captureToImage())
        capture("zoom-pinched-balance")
        // The pinch must visibly change the rendered chart (fit -> zoomed).
        assertTrue(
            "The pinch did not change the rendered chart",
            !fitted.contentEquals(zoomed),
        )
        dismissAnrDialogs()
        pressBack()
        waitForZoomViewerGone()
        composeRule.onNodeWithTag("report_png").assertIsDisplayed()
        assertEquals(before, ledgerHash())
    }

    @Test
    fun heatmapMonthlyGridTapOpensTheZoomViewer() {
        val before = ledgerHash()
        openReportsAnd("reports_heatmap")
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("report_png").fetchSemanticsNodes().isNotEmpty()
        }
        dismissAnrDialogs()
        // Issue #108: the monthly grid is now the one and only chart on the
        // report screen, at the top of the scrollable panel, so no scroll is
        // needed before the tap.
        composeRule.onNodeWithTag("report_png").assertIsDisplayed()
        composeRule.onNodeWithTag("report_png").performClick()
        waitForZoomViewer()
        dismissAnrDialogs()
        pressBack()
        waitForZoomViewerGone()
        composeRule.onNodeWithTag("report_png").assertIsDisplayed()
        assertEquals(before, ledgerHash())
    }

    @Test
    fun payPeriodSheetTapOpensTheZoomViewerInLandscape() {
        // Lock to landscape first so the screen's own landscape request is a
        // no-op (a mid-test orientation change would recreate the activity
        // and drop the compose hierarchy).
        val device = androidx.test.uiautomator.UiDevice
            .getInstance(InstrumentationRegistry.getInstrumentation())
        device.setOrientationLeft()
        // Let the rotation settle before the compose content is set.
        device.waitForIdle()
        Thread.sleep(1_500)
        val before = ledgerHash()
        openReportsAnd("reports_pay_period", scrollToTag = true)
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("pay_period_png").fetchSemanticsNodes().isNotEmpty()
        }
        dismissAnrDialogs()
        composeRule.onNodeWithTag("pay_period_png").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("report_chart_zoom").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("report_chart_zoom").assertIsDisplayed()
        // Issue #109: the viewer renders the hi-res sheet (2x, ~6.5 MB PNG)
        // on the shared renderer first; wait for the image itself, not just
        // the dialog, and give the RAM-constrained emulator extra time.
        composeRule.waitUntil(40_000) {
            runCatching {
                composeRule.onNodeWithTag("report_chart_zoom_image").assertIsDisplayed()
            }.isSuccess
        }
        capture("zoom-fit-pay-period-landscape")
        // Diagnostics for the landscape dialog layout (pulled with the
        // captures): the window hierarchy shows the dialog window bounds.
        val dump = File(
            InstrumentationRegistry.getInstrumentation().targetContext.filesDir,
            "qa/I101/pay-period-window.xml",
        )
        device.dumpWindowHierarchy(dump)
        composeRule.onNodeWithTag("report_chart_zoom_image").assertIsDisplayed()
        dismissAnrDialogs()
        pressBack()
        waitForZoomViewerGone()
        composeRule.onNodeWithTag("pay_period_png").assertIsDisplayed()
        assertEquals(before, ledgerHash())
    }

    /**
     * Issue #142: rotating while the viewer is open recreates the activity.
     * The saved "open" state returns, so the viewer must re-request its
     * hi-res render instead of hanging on a blank screen - in both
     * orientations.
     */
    @Test
    fun rotatingWhileZoomedRestoresTheChartInBothOrientations() {
        val device = androidx.test.uiautomator.UiDevice
            .getInstance(InstrumentationRegistry.getInstrumentation())
        device.setOrientationNatural()
        device.waitForIdle()
        Thread.sleep(1_500)
        openReportsAnd("reports_balance")
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("report_png").fetchSemanticsNodes().isNotEmpty()
        }
        dismissAnrDialogs()
        composeRule.onNodeWithTag("report_png").performClick()
        waitForZoomViewer()

        device.setOrientationLeft()
        device.waitForIdle()
        Thread.sleep(1_500)
        // After recreation the viewer re-opens and the image must return.
        composeRule.waitUntil(40_000) {
            runCatching {
                composeRule.onNodeWithTag("report_chart_zoom_image").assertIsDisplayed()
            }.isSuccess
        }

        device.setOrientationNatural()
        device.waitForIdle()
        Thread.sleep(1_500)
        composeRule.waitUntil(40_000) {
            runCatching {
                composeRule.onNodeWithTag("report_chart_zoom_image").assertIsDisplayed()
            }.isSuccess
        }
        dismissAnrDialogs()
        pressBack()
    }
}
