package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasAnyAncestor
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.unit.dp
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.Until
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.FixMethodOrder
import org.junit.Test
import org.junit.runners.MethodSorters
import java.io.File

/**
 * I15/8C acceptance cases for the on-screen Month report, the month selector
 * and the Sharesheet handoff (T-REP-MONTH-01, T-REP-SHARE-01) on the
 * calendar fixture.
 *
 * The real Sharesheet chooser backgrounds the test's host activity, which
 * the harness cannot survive, so the tests that open the real chooser run
 * last (z-prefixed names) and never touch the app afterwards. Repeat-share
 * and attachment immutability behavior is pinned by ReportShareCacheTest.
 */
@FixMethodOrder(MethodSorters.NAME_ASCENDING)
class MonthReportShareTest : CalendarUiTestBase() {

    private val device: UiDevice
        get() = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())

    private fun openMonthReport() {
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("reports_month_report").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("reports_month_report").performClick()
        composeRule.waitUntil(15_000) {
            composeRule.onAllNodesWithTag("month_report_period_1").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("month_report_period_1").assertIsDisplayed()
    }

    private fun shareFiles(extension: String): List<File> {
        val directory = File(
            InstrumentationRegistry.getInstrumentation().targetContext.cacheDir,
            "report-share",
        )
        return directory.listFiles()?.filter { it.name.endsWith(extension) }?.sortedBy { it.name } ?: emptyList()
    }

    private fun sha256(file: File): String =
        java.security.MessageDigest.getInstance("SHA-256")
            .digest(file.readBytes())
            .joinToString("") { "%02x".format(it) }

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
        // A13/A14: the period range, payday, and today-total rows keep their
        // full text without ellipsis or overlap.
        composeRule.exactTextNode("Jan 11 \u2192 Jan 24")
            .assertTextFits("Jan 11 \u2192 Jan 24", maxLines = 1)
        composeRule.exactTextNode("Payday Jan 30").assertTextFits("Payday Jan 30", maxLines = 1)
        assertCellsDoNotOverlap(
            composeRule.exactTextNode("Jan 11 \u2192 Jan 24"),
            composeRule.exactTextNode("Payday Jan 30"),
            "month report period row",
        )
        composeRule.exactTextNode("90.00 h").assertTextFits("90.00 h", maxLines = 1)
        composeRule.exactTextNode("20.00 h").assertTextFits("20.00 h", maxLines = 1)
    }

    @Test
    fun monthReportCategoryLabelsStayHorizontalWithoutOverlap() {
        // Issue #32: the period totals string used to squeeze the weighted
        // category label to a zero-width column, stacking "Annual leave"
        // one letter per line underneath the totals text. The category rows
        // now stack label above totals, so the label must be a wide single
        // line and the totals line must start below it, never on top of it.
        setAppContent()
        openMonthReport()
        val inPeriodOne = hasAnyAncestor(hasTestTag("month_report_period_1"))
        val label = composeRule.onNode(
            hasText("Annual leave") and inPeriodOne,
        )
        val totals = composeRule.onNode(
            hasText("6.00 earned \u00b7 14.00 used \u00b7 92.00 at close", substring = true) and
                inPeriodOne,
        )
        label.assertIsDisplayed()
        totals.assertIsDisplayed()
        // Window evidence for the visual review of the fixed rows.
        capture("issue32-month-report-period-rows")
        val labelBounds = label.fetchSemanticsNode().boundsInRoot
        val totalsBounds = totals.fetchSemanticsNode().boundsInRoot
        with(composeRule.density) {
            assertTrue(
                "The category label collapsed to a character stack " +
                    "(width=${labelBounds.width.toDp()}, height=${labelBounds.height.toDp()}).",
                labelBounds.width >= 80.dp.toPx(),
            )
            assertTrue(
                "The category label wrapped vertically " +
                    "(height=${labelBounds.height.toDp()}).",
                labelBounds.height <= 32.dp.toPx(),
            )
        }
        assertTrue(
            "The totals line overlaps the category label " +
                "(totals top=${totalsBounds.top}, label bottom=${labelBounds.bottom}).",
            totalsBounds.top >= labelBounds.bottom,
        )
    }

    @Test
    fun monthSelectorSwitchesTheReportMonth() {
        setAppContent()
        openMonthReport()
        composeRule.onNodeWithTag("month_report_month").performClick()
        composeRule.waitUntil(10_000) {
            composeRule.onAllNodesWithText("February").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("February").performClick()
        // The selector and header now say February; the January rows are gone.
        composeRule.waitUntil(15_000) {
            composeRule.onAllNodesWithText("January").fetchSemanticsNodes().isEmpty()
        }
        assertTrue(
            "The January period row survived the month switch.",
            composeRule.onAllNodesWithText("Jan 11 \u2192 Jan 24").fetchSemanticsNodes().isEmpty(),
        )
    }

    @Test
    fun monthReportShowsYearPayPeriodNumbers() {
        // Issue #58: the card heading shows the pay period of the year
        // (the ledger's pay_period_number), not its position inside the
        // selected month. February's periods are PP3 and PP4, which used
        // to render as "Period 1" and "Period 2".
        setAppContent()
        openMonthReport()
        dismissAnrDialogs()
        composeRule.onNodeWithTag("month_report_month").performClick()
        // This host's emulator opens the dropdown slowly; allow it more
        // time than the other switch test before giving up.
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("February").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("February").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Pay period 3").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Pay period 3").assertIsDisplayed()
        composeRule.onNodeWithText("Pay period 4").performScrollTo().assertIsDisplayed()
        // Window evidence for the visual review of the corrected headings.
        capture("issue58-month-report-february-periods")
    }

    @Test
    fun zMonthReportSharePngWritesTheSharedRendererBytes() {
        setAppContent()
        openMonthReport()
        composeRule.onNodeWithTag("month_report_share").performClick()
        composeRule.onNodeWithText("Share as PNG").performClick()
        device.wait(Until.hasObject(By.text("Share the report")), 15_000)
        device.pressBack()
        val pngs = shareFiles("png")
        assert(pngs.isNotEmpty()) { "No PNG was written to the report-share cache." }
        // The exact month-1920 shared-renderer bytes (desktop golden).
        assertEquals(
            "c4dc039285f29dedff0fd98aa4f308e5118277cd9a57e91c43548479e16924dd",
            sha256(pngs.first()),
        )
    }

    @Test
    fun zMonthReportSharePdfOpensTheSharesheet() {
        setAppContent()
        openMonthReport()
        composeRule.onNodeWithTag("month_report_share").performClick()
        composeRule.onNodeWithText("Share as PDF").performClick()
        // One tap opens the native Sharesheet with the rendered attachment.
        val chooser = device.wait(Until.hasObject(By.text("Share the report")), 15_000)
        assert(chooser != null) { "The Sharesheet did not open." }
        device.pressBack()
        val pdfs = shareFiles("pdf")
        assert(pdfs.isNotEmpty()) { "No PDF was written to the report-share cache." }
        assert(pdfs.first().length() > 0L) { "The shared PDF is empty." }
    }
}
