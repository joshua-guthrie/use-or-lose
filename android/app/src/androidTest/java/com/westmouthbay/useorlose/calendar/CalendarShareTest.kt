package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.Until
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Test
import java.io.File

/**
 * Calendar Share (T-CAL-SHARE-01): the toolbar share renders the displayed
 * Calendar month as the shared US Letter landscape PDF with balances as of
 * Today (the fixture's frozen 2026-01-16), byte-identical to the desktop
 * `calendar-pdf` golden.
 *
 * The real Sharesheet chooser backgrounds the test's host activity, which
 * the harness cannot survive, so this test opens the chooser once and never
 * touches the app again afterwards. The repeat-share and attachment
 * immutability behavior is pinned by ReportShareCacheTest.
 */
class CalendarShareTest : CalendarUiTestBase() {

    private val device: UiDevice
        get() = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())

    private val context
        get() = InstrumentationRegistry.getInstrumentation().targetContext

    @Before
    fun clearReportShareCache() {
        File(context.cacheDir, "report-share").listFiles()?.forEach { it.delete() }
    }

    private fun sharePdfs(): List<File> {
        val directory = File(context.cacheDir, "report-share")
        return directory.listFiles()?.filter { it.name.endsWith("pdf") }?.sortedBy { it.name } ?: emptyList()
    }

    private fun sha256(file: File): String =
        java.security.MessageDigest.getInstance("SHA-256")
            .digest(file.readBytes())
            .joinToString("") { "%02x".format(it) }

    @Test
    fun calendarShareProducesTheDesktopCalendarPdfBytes() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_share").performClick()
        val chooser = device.wait(Until.hasObject(By.text("Share the report")), 20_000)
        assert(chooser != null) { "The Sharesheet did not open." }
        device.pressBack()
        val pdfs = sharePdfs()
        assert(pdfs.isNotEmpty()) { "No PDF was written to the report-share cache." }
        // The exact bytes the desktop `calendar-pdf` produces for the same
        // month and Today. The pin asserts the committed desktop golden
        // (tests/goldens/renderer/manifest.json, calendar-pdf); it was
        // updated to that golden, replacing the retired pre-#150 pin, with
        // the owner's approval on issue #236.
        assertEquals(
            "6046b9053e2a5b802023f79c0d55cf3c2bd1411a46a96fb4d282b2e50065ce77",
            sha256(pdfs.first()),
        )
    }
}
