package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.graphics.toPixelMap
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipeUp
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.Until
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.FixMethodOrder
import org.junit.Test
import org.junit.runners.MethodSorters
import java.io.File

/**
 * Issue #108/#109 acceptance cases for the Calendar heatmap report on the
 * pinned calendar fixture: the screen shows exactly one graphic (the #85
 * 3x4 monthly grid), the year strip / summary table / caption / Year-Month
 * toggle are gone, the YEAR and category chips stay, and Share writes one
 * HI-RES monthly PNG (2x, the issue #109 zoom/share render; the old
 * dual-attachment share is retired).
 *
 * The real Sharesheet chooser backgrounds the test's host activity, which
 * the harness cannot survive, so the test that opens the real chooser runs
 * last (z-prefixed name) and never touches the app afterwards.
 */
@FixMethodOrder(MethodSorters.NAME_ASCENDING)
class HeatmapReportScreenTest : CalendarUiTestBase() {

    override fun captureDirectory(): String = "qa/I108"

    private val device: UiDevice
        get() = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())

    private fun openHeatmap() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Month report").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("reports_heatmap").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("report_png").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("report_png").assertIsDisplayed()
    }

    private fun heatmapShareFiles(): List<File> {
        val directory = File(
            InstrumentationRegistry.getInstrumentation().targetContext.cacheDir,
            "report-share",
        )
        return directory.listFiles()
            ?.filter { it.name.startsWith("use-or-lose-heatmap") }
            ?.sortedBy { it.name }
            ?: emptyList()
    }

    /** PNG IHDR width/height (big-endian ints at byte offsets 16 and 20). */
    private fun pngDimensions(bytes: ByteArray): Pair<Int, Int> {
        fun intAt(offset: Int): Int =
            ((bytes[offset].toInt() and 0xFF) shl 24) or
                ((bytes[offset + 1].toInt() and 0xFF) shl 16) or
                ((bytes[offset + 2].toInt() and 0xFF) shl 8) or
                (bytes[offset + 3].toInt() and 0xFF)
        return intAt(16) to intAt(20)
    }

    private fun sha256(file: File): String =
        java.security.MessageDigest.getInstance("SHA-256")
            .digest(file.readBytes())
            .joinToString("") { "%02x".format(it) }

    /** The displayed chart's pixels, to pin that a re-render happened. */
    private fun chartPixels(): IntArray {
        val image = composeRule.onNodeWithTag("report_png").captureToImage()
        val map = image.toPixelMap()
        return map.buffer.copyOf(map.width * map.height)
    }

    @Test
    fun heatmapScreenShowsOneMonthlyGraphicAndKeepsTheCategoryChip() {
        // Portrait for the evidence capture, whatever orientation an earlier
        // suite left behind (the pay-period walk locks the device landscape).
        device.setOrientationNatural()
        openHeatmap()
        // Exactly one graphic: the monthly grid in the fixed chart slot.
        // No second PNG slot, no summary table, no caption, no view toggle.
        assertTrue(
            "The #85 second-PNG slot is still rendered.",
            composeRule.onAllNodesWithTag("report_monthly_png").fetchSemanticsNodes().isEmpty(),
        )
        assertTrue(
            "The summary table is still rendered.",
            composeRule.onAllNodesWithTag("heatmap_cell_count").fetchSemanticsNodes().isEmpty() &&
                composeRule.onAllNodesWithTag("heatmap_maximum").fetchSemanticsNodes().isEmpty(),
        )
        assertTrue(
            "The Year/Month view toggle is still rendered.",
            composeRule.onAllNodesWithTag("heatmap_view").fetchSemanticsNodes().isEmpty(),
        )
        // The year chip, the category chip and the share button stay.
        composeRule.onNodeWithTag("heatmap_year").assertIsDisplayed()
        composeRule.onNodeWithText("2026", substring = true).assertIsDisplayed()
        composeRule.onNodeWithTag("heatmap_filter").assertIsDisplayed()
        composeRule.onNodeWithTag("report_share").assertIsDisplayed()
        // Issue #108 layout: the tall monthly grid renders inside the
        // scrollable panel at its natural size (the semantics bounds of
        // scrollable content are the viewport-clipped portion, so the
        // unclipped proof is the scrolled legend capture below).
        composeRule.waitForIdle()
        Thread.sleep(2_000)
        capture("heatmap-single-graphic")
        // Scroll the panel to the bottom so the 4-swatch 0-12 h legend at the
        // graphic's bottom edge is evidenced too (the fixed-slot layout used
        // to center-crop the legend off screen).
        composeRule.onNodeWithTag("report_png").performTouchInput {
            repeat(10) { swipeUp() }
        }
        composeRule.waitForIdle()
        Thread.sleep(1_500)
        capture("heatmap-single-graphic-legend")
    }

    @Test
    fun heatmapCategoryChipSwitchRerendersTheSingleGraphic() {
        device.setOrientationNatural()
        openHeatmap()
        val before = chartPixels()
        dismissAnrDialogs()
        composeRule.onNodeWithTag("heatmap_filter").performClick()
        composeRule.waitUntil(10_000) {
            composeRule.onAllNodesWithText("Annual used").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Annual used").performClick()
        // The chip now says "Annual used" and the one graphic re-renders.
        // Pin the re-render by pixels: the annual grid differs from the
        // all-used grid, so the report_png pixels must change (the earlier
        // capture raced the re-render and recorded the stale all-used
        // graphic - the image review caught it).
        composeRule.waitUntil(30_000) {
            runCatching { !before.contentEquals(chartPixels()) }.getOrDefault(false)
        }
        composeRule.onNodeWithTag("report_png").assertIsDisplayed()
        composeRule.waitForIdle()
        Thread.sleep(2_000)
        capture("heatmap-annual-used")
        // Still exactly one graphic, still no table/toggle.
        assertTrue(
            "The #85 second-PNG slot reappeared after the filter switch.",
            composeRule.onAllNodesWithTag("report_monthly_png").fetchSemanticsNodes().isEmpty(),
        )
        assertTrue(
            "The summary table reappeared after the filter switch.",
            composeRule.onAllNodesWithTag("heatmap_maximum").fetchSemanticsNodes().isEmpty(),
        )
    }

    @Test
    fun heatmapYearChipSwitchRerendersTheGraphicForThatYear() {
        // Seed a second leave year (2027, no transactions) so the year
        // chip has another entry to pick.
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        val ledger2027 = """
            {
              "schema_version": 1,
              "leave_year": 2027,
              "leave_year_start": "2027-01-01",
              "leave_year_end": "2027-12-31",
              "starting_balances": {"annual": 0},
              "carryover_from_previous_year": {},
              "pay_periods": [],
              "transactions": []
            }
        """.trimIndent()
        kotlinx.coroutines.runBlocking {
            val opened = coordinator.open() as com.westmouthbay.useorlose.storage.OpenResult.Ready
            val candidate = StoreCandidate(opened.snapshot.files)
                .put("leave_years/2027.json", ledger2027)
            val published = coordinator.publish(candidate, opened.snapshot.generationId, "heatmap-2027-seed")
            check(published is com.westmouthbay.useorlose.storage.PublishResult.Published)
        }
        device.setOrientationNatural()
        openHeatmap()
        val before = chartPixels()
        dismissAnrDialogs()
        composeRule.onNodeWithTag("heatmap_year").performClick()
        composeRule.waitUntil(10_000) {
            composeRule.onAllNodesWithText("2027").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("2027").performClick()
        // The chip now says 2027 and the grid re-renders for that year.
        composeRule.waitUntil(30_000) {
            runCatching { !before.contentEquals(chartPixels()) }.getOrDefault(false)
        }
        composeRule.onNodeWithTag("heatmap_year").assertIsDisplayed()
        composeRule.onNodeWithText("2027", substring = true).assertIsDisplayed()
        composeRule.waitForIdle()
        Thread.sleep(2_000)
        capture("heatmap-year-2027")
    }

    @Test
    fun zHeatmapShareWritesOneMonthlyPng() {
        device.setOrientationNatural()
        openHeatmap()
        val before = heatmapShareFiles().map { it.name }.toSet()
        composeRule.onNodeWithTag("report_share").performClick()
        // One tap opens the native Sharesheet with the one monthly PNG.
        val chooser = device.wait(Until.hasObject(By.text("Share the report")), 15_000)
        assert(chooser != null) { "The Sharesheet did not open." }
        // Let the chooser window settle before the capture (the earlier
        // captures missed the overlay because the screenshot raced it).
        device.waitForIdle()
        Thread.sleep(2_000)
        capture("heatmap-share-chooser")
        device.pressBack()
        val newFiles = heatmapShareFiles().filter { it.name !in before }
        assertEquals(
            "Expected exactly one new heatmap PNG in the share cache.",
            1,
            newFiles.size,
        )
        val shared = newFiles.single()
        assertTrue(
            "The shared file is not the plain heatmap name: ${shared.name}",
            shared.name.startsWith("use-or-lose-heatmap-") && !shared.name.contains("-monthly-"),
        )
        val bytes = shared.readBytes()
        assertTrue("The shared PNG is empty.", bytes.isNotEmpty())
        // Issue #114: Share exports the 4x TRUE re-render of the monthly
        // grid, not the standard 864x1516 graphic (the desktop golden
        // heatmap-monthly-hi entry, all-used + view=monthly on the pinned
        // calendar fixture with the frozen 2026-01-16 clock).
        assertEquals(Pair(3456, 6064), pngDimensions(bytes))
        assertEquals(
            "376cd5d16721383be7e79d81a34712d2e7922e6e7a10e8ffbedfad0208fc499d",
            sha256(shared),
        )
        // Evidence: keep a copy of the exact shared bytes under qa/I108, then
        // remove the cache copy so the Month-report share test's single-PNG
        // assumption in this instrumentation run stays true.
        val evidence = File(
            InstrumentationRegistry.getInstrumentation().targetContext.filesDir,
            "qa/I108/shared-heatmap-monthly.png",
        )
        evidence.parentFile?.mkdirs()
        runCatching { shared.copyTo(evidence, overwrite = true) }
        shared.delete()
    }
}
