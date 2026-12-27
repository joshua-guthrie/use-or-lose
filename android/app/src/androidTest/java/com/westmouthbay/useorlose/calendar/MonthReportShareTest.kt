package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasAnyAncestor
import androidx.compose.ui.test.hasScrollAction
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipeLeft
import androidx.compose.ui.test.swipeRight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.Until
import com.westmouthbay.useorlose.core.MonthPeriod
import com.westmouthbay.useorlose.core.MonthReportResult
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StorageSnapshot
import com.westmouthbay.useorlose.ui.theme.UseOrLoseTheme
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.FixMethodOrder
import org.junit.Test
import org.junit.runners.MethodSorters
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.time.LocalDate

/**
 * I15/8C and I145 acceptance cases for the on-screen Month report table, the
 * month selector and the Sharesheet handoff (T-REP-MONTH-01, T-REP-SHARE-01)
 * on the calendar fixture. I145 replaces the stacked category rows with a
 * per-period Leave Type | Earned | Used | At Close grid and a two-column
 * Today grid (Leave Type | Balance): columns resolve once per month against
 * the bounded card content width, and each grid pans horizontally only when
 * its floors overflow the card.
 *
 * The real Sharesheet chooser backgrounds the test's host activity, which
 * the harness cannot survive, so the tests that open the real chooser run
 * last (z-prefixed names) and never touch the app afterwards. Repeat-share
 * and attachment immutability behavior is pinned by ReportShareCacheTest.
 */
@FixMethodOrder(MethodSorters.NAME_ASCENDING)
class MonthReportShareTest : CalendarUiTestBase() {

    override fun captureDirectory(): String = "qa/I145"

    private val device: UiDevice
        get() = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())

    private val context
        get() = InstrumentationRegistry.getInstrumentation().targetContext

    private fun openMonthReport() {
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("reports_month_report").fetchSemanticsNodes().isNotEmpty()
        }
        // Scroll the entry row into view before tapping so the shorter
        // landscape viewport reaches it too (I145-03).
        composeRule.onNodeWithTag("reports_month_report").performScrollTo().performClick()
        composeRule.waitUntil(15_000) {
            composeRule.onAllNodesWithTag("month_report_period_1").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("month_report_period_1").assertIsDisplayed()
    }

    private fun isLandscape(): Boolean {
        val rotation = device.displayRotation
        return rotation == android.view.Surface.ROTATION_90 ||
            rotation == android.view.Surface.ROTATION_270
    }

    /** The root-coordinate bounds of one tagged cell on the unmerged tree. */
    private fun cellBounds(tag: String): Rect =
        composeRule.onNodeWithTag(tag, useUnmergedTree = true).fetchSemanticsNode().boundsInRoot

    /** Asserts two cells share a column edge within [tolerance] px. */
    private fun assertColumnEdges(
        first: Rect,
        second: Rect,
        contextLabel: String,
        tolerance: Float = 1f,
    ) {
        assertTrue(
            "column left edges drift in $contextLabel (${first.left} vs ${second.left})",
            Math.abs(first.left - second.left) <= tolerance,
        )
        assertTrue(
            "column right edges drift in $contextLabel (${first.right} vs ${second.right})",
            Math.abs(first.right - second.right) <= tolerance,
        )
    }

    /** True when no month grid on screen attached a horizontal scroller. */
    private fun assertNoHorizontalScrollAffordance() {
        assertTrue(
            "the period 1 grid must fit without a scroller",
            composeRule.onAllNodesWithTag("month_report_period_1_scroll").fetchSemanticsNodes().isEmpty(),
        )
        assertTrue(
            "the period 2 grid must fit without a scroller",
            composeRule.onAllNodesWithTag("month_report_period_2_scroll").fetchSemanticsNodes().isEmpty(),
        )
        assertTrue(
            "the Today grid must fit without a scroller",
            composeRule.onAllNodesWithTag("month_report_today_scroll").fetchSemanticsNodes().isEmpty(),
        )
        assertTrue(
            "no scroll hint may render when every grid fits",
            composeRule.onAllNodesWithText("Scroll sideways to see all columns.")
                .fetchSemanticsNodes().isEmpty(),
        )
    }

    /**
     * Brings a below-fold target into view by scrolling the screen's
     * vertical scroller through its semantics `ScrollBy` action. A single
     * `performScrollTo` can land short on a short viewport (the node is
     * unplaced until the viewport reaches it, so its zero bounds compute a
     * partial jump), and swipe gestures can be eaten by the system gesture
     * navigation; the semantics action scrolls the scroller directly.
     */
    private fun scrollUntilDisplayed(tag: String) {
        val deadline = System.currentTimeMillis() + 20_000
        while (System.currentTimeMillis() < deadline) {
            dismissAnrDialogs()
            if (runCatching {
                    composeRule.onNodeWithTag(tag).assertIsDisplayed()
                    true
                }.getOrDefault(false)
            ) {
                return
            }
            runCatching {
                composeRule.onNode(hasScrollAction())
                    .performSemanticsAction(SemanticsActions.ScrollBy) { scrollBy ->
                        scrollBy(0f, 600f)
                    }
            }
            composeRule.waitForIdle()
        }
        composeRule.onNodeWithTag(tag).assertIsDisplayed()
    }

    private fun shareFiles(extension: String): List<File> {
        val directory = File(context.cacheDir, "report-share")
        return directory.listFiles()?.filter { it.name.endsWith(extension) }?.sortedBy { it.name } ?: emptyList()
    }

    private fun sha256(file: File): String =
        java.security.MessageDigest.getInstance("SHA-256")
            .digest(file.readBytes())
            .joinToString("") { "%02x".format(it) }

    /** The store snapshot before any app entry or after sharing, untouched by UI. */
    private fun storeSnapshot(): StorageSnapshot = runBlocking {
        val opened = dependencies.store.open()
        check(opened is OpenResult.Ready) { "store not ready: $opened" }
        opened.snapshot
    }

    // ------------------------------------------------------------------
    // I145-01 / I145-03: the January figures, the exact table cells and
    // Today's two-column grid (A13/A14 carried over from I136).
    // ------------------------------------------------------------------

    @Test
    fun monthReportIncludesAccrualsNotSavedInTheStore() {
        val name = "leave_years/2026.json"
        val seeded = storeSnapshot()
        val ledger = JSONObject(seeded.files.getValue(name))
        val saved = ledger.getJSONArray("transactions")
        val sparse = JSONArray()
        for (index in 0 until saved.length()) {
            val row = saved.getJSONObject(index)
            if (row.optString("source") != "auto_accrual") sparse.put(row)
        }
        assertTrue(sparse.length() < saved.length())
        val candidate = StoreCandidate(seeded.files)
            .put(name, ledger.put("transactions", sparse).toString())
        val published = runBlocking {
            dependencies.store.publish(candidate, seeded.generationId, "I218 sparse fixture")
        }
        check(published is PublishResult.Published) { "could not seed sparse fixture: $published" }
        val beforeRead = storeSnapshot()

        setAppContent()
        openMonthReport()
        val annualRow = "month_report_period_1_row_annual"
        composeRule.onNodeWithTag(annualRow).performScrollTo().assertIsDisplayed()
        composeRule.rowTextNode(annualRow, "6.00").assertIsDisplayed()
        composeRule.rowTextNode(annualRow, "92.00").assertIsDisplayed()
        capture("I218-sparse-pp1")
        val sickRow = "month_report_period_2_row_sick"
        scrollUntilDisplayed(sickRow)
        composeRule.rowTextNode(sickRow, "4.00").assertIsDisplayed()
        composeRule.rowTextNode(sickRow, "28.00").assertIsDisplayed()
        capture("I218-sparse-pp2")
        assertEquals(beforeRead, storeSnapshot())
    }

    @ColumnSanity
    @Test
    fun monthReportShowsJanuaryPeriodOneFigures() {
        setAppContent()
        openMonthReport()
        val period1 = hasAnyAncestor(hasTestTag("month_report_period_1"))
        // Period 1 from Jan 11-24, Jan 30 payday (T-REP-MONTH-01), scoped to
        // the period card so the exact dates never leak into other cards.
        composeRule.onNode(hasText("Jan 11 \u2192 Jan 24") and period1).assertIsDisplayed()
        composeRule.onNode(hasText("Payday Jan 30") and period1).assertIsDisplayed()
        // I136 A13 one-line checks at the default scale, with the vertical
        // order of span -> payday -> table header replacing the old
        // horizontal-overlap check.
        composeRule.onNode(hasText("Jan 11 \u2192 Jan 24") and period1)
            .assertTextFits("Jan 11 \u2192 Jan 24", maxLines = 1)
        composeRule.onNode(hasText("Payday Jan 30") and period1)
            .assertTextFits("Payday Jan 30", maxLines = 1)
        val spanBounds = composeRule.onNode(hasText("Jan 11 \u2192 Jan 24") and period1)
            .fetchSemanticsNode().boundsInRoot
        val paydayBounds = composeRule.onNode(hasText("Payday Jan 30") and period1)
            .fetchSemanticsNode().boundsInRoot
        assertTrue(
            "the span must sit above the payday (span bottom ${spanBounds.bottom} vs payday top ${paydayBounds.top})",
            spanBounds.bottom <= paydayBounds.top + 1f,
        )
        val headerRowBounds = composeRule.onNodeWithTag("month_report_period_1_header")
            .fetchSemanticsNode().boundsInRoot
        assertTrue(
            "the table header must sit below the payday line",
            paydayBounds.bottom <= headerRowBounds.top + 1f,
        )
        // The four exact table headings, in column order.
        val headings = listOf("Leave Type", "Earned", "Used", "At Close")
        composeRule.onNodeWithTag("month_report_period_1_row_annual").performScrollTo()
        for (heading in headings) {
            composeRule.rowTextNode("month_report_period_1_header", heading)
                .assertTextFits(heading, maxLines = 2)
        }
        val headingBounds = headings.map { heading ->
            composeRule.rowTextNode("month_report_period_1_header", heading)
                .fetchSemanticsNode().boundsInRoot
        }
        assertTrue(
            "the table headings must read left to right",
            headingBounds.zipWithNext().all { (left, right) -> left.left < right.left },
        )
        // The annual row's four exact cells (Annual 6 earned, 14 used, 92 at
        // close) and the sick row's (4, 0, 24), no combined totals string.
        // Cells are verified through their real single-line layouts (the
        // row is scrolled into view first, which is what places it).
        composeRule.onNodeWithTag("month_report_period_1_row_annual").performScrollTo().assertIsDisplayed()
        composeRule.rowTextNode("month_report_period_1_row_annual", "Annual leave")
            .assertTextFits("Annual leave", maxLines = 2)
        composeRule.rowTextNode("month_report_period_1_row_annual", "6.00").assertTextFits("6.00", maxLines = 1)
        composeRule.rowTextNode("month_report_period_1_row_annual", "14.00").assertTextFits("14.00", maxLines = 1)
        composeRule.rowTextNode("month_report_period_1_row_annual", "92.00").assertTextFits("92.00", maxLines = 1)
        composeRule.onNodeWithTag("month_report_period_1_row_sick").performScrollTo().assertIsDisplayed()
        composeRule.rowTextNode("month_report_period_1_row_sick", "Sick leave")
            .assertTextFits("Sick leave", maxLines = 2)
        composeRule.rowTextNode("month_report_period_1_row_sick", "4.00").assertTextFits("4.00", maxLines = 1)
        composeRule.rowTextNode("month_report_period_1_row_sick", "0.00").assertTextFits("0.00", maxLines = 1)
        composeRule.rowTextNode("month_report_period_1_row_sick", "24.00").assertTextFits("24.00", maxLines = 1)
        // Period 2 remains in January, with its own span, payday and figures.
        val period2 = hasAnyAncestor(hasTestTag("month_report_period_2"))
        composeRule.onNode(hasText("Pay period 2") and period2).performScrollTo().assertIsDisplayed()
        scrollUntilDisplayed("month_report_period_2_row_annual")
        composeRule.onNode(hasText("Jan 25 \u2192 Feb 7") and period2)
            .assertTextFits("Jan 25 \u2192 Feb 7", maxLines = 1)
        composeRule.onNode(hasText("Payday Feb 13") and period2)
            .assertTextFits("Payday Feb 13", maxLines = 1)
        composeRule.onNodeWithTag("month_report_period_2_row_annual_earned", useUnmergedTree = true)
            .assertTextFits("6.00", maxLines = 1)
        composeRule.onNodeWithTag("month_report_period_2_row_annual_used", useUnmergedTree = true)
            .assertTextFits("3.00", maxLines = 1)
        composeRule.onNodeWithTag("month_report_period_2_row_annual_at_close", useUnmergedTree = true)
            .assertTextFits("95.00", maxLines = 1)
        // I145-03: Today's balances keep their " h" suffix, scoped to their
        // own rows, with Leave Type | Balance headers and no period columns.
        // Each row's count runs while the row is visible: content that
        // scrolls out of the viewport is unplaced again (zero bounds), so
        // geometry checks must not run after scrolling past the row.
        scrollUntilDisplayed("month_report_today_header")
        composeRule.assertRowCellsDoNotOverlap("month_report_today_header", 2)
        composeRule.rowTextNode("month_report_today_header", "Leave Type")
            .assertTextFits("Leave Type", maxLines = 2)
        composeRule.rowTextNode("month_report_today_header", "Balance")
            .assertTextFits("Balance", maxLines = 1)
        // A long label lives in its own Today row (the first, admin) and
        // wraps at most twice.
        scrollUntilDisplayed("month_report_today_row_admin")
        composeRule.assertRowCellsDoNotOverlap("month_report_today_row_admin", 2)
        composeRule.rowTextNode("month_report_today_row_admin", "Administrative leave")
            .assertTextFits("Administrative leave", maxLines = 2)
        composeRule.rowTextNode("month_report_today_row_admin", "0.00 h")
            .assertTextFits("0.00 h", maxLines = 1)
        scrollUntilDisplayed("month_report_today_row_annual")
        composeRule.assertRowCellsDoNotOverlap("month_report_today_row_annual", 2)
        composeRule.rowTextNode("month_report_today_row_annual", "Annual leave")
            .assertTextFits("Annual leave", maxLines = 2)
        composeRule.rowTextNode("month_report_today_row_annual", "90.00 h")
            .assertTextFits("90.00 h", maxLines = 1)
        scrollUntilDisplayed("month_report_today_row_sick")
        composeRule.assertRowCellsDoNotOverlap("month_report_today_row_sick", 2)
        composeRule.rowTextNode("month_report_today_row_sick", "20.00 h")
            .assertTextFits("20.00 h", maxLines = 1)
        // No Earned/Used/At Close columns under Today.
        for (columnHeading in listOf("Earned", "Used", "At Close")) {
            assertTrue(
                "Today must not carry a $columnHeading column",
                composeRule.onAllNodes(
                    hasText(columnHeading) and hasAnyAncestor(hasTestTag("month_report_today")),
                    useUnmergedTree = true,
                ).fetchSemanticsNodes().isEmpty(),
            )
        }
        // The accessibility tree for the TalkBack announcement review: the
        // figure cells carry their category/metric/amount descriptions.
        device.dumpWindowHierarchy(
            File(context.filesDir, "qa/I145/month-report-january-window.xml"),
        )
        capture("month-report-today")
    }

    // ------------------------------------------------------------------
    // I145-02: header/body geometry at the reference size, portrait and
    // landscape, with the capture named by the actual orientation.
    // ------------------------------------------------------------------

    @ColumnSanity
    @Test
    fun monthReportPeriodTablesAlignHeadersAndFullLabels() {
        setAppContent()
        openMonthReport()
        val period1Header = "month_report_period_1_header"
        // Header geometry first (visible after entry). Below-fold rows are
        // not placed until scrolled into view, so each row inspection
        // starts with a scroll to the row itself.
        composeRule.assertRowCellsDoNotOverlap(period1Header, 4)
        for (heading in listOf("Leave Type", "Earned", "Used", "At Close")) {
            composeRule.rowTextNode(period1Header, heading).assertTextFits(heading, maxLines = 2)
        }
        val headerCellBounds = listOf("leave_type", "earned", "used", "at_close").associateWith { columnId ->
            cellBounds("${period1Header}_$columnId")
        }
        // The annual row: four nonoverlapping cells, a two-line label,
        // one-line figures, realized End/Start alignment, full character
        // consumption and unchanged bodyMedium sizing.
        composeRule.onNodeWithTag("month_report_period_1_row_annual").performScrollTo()
        composeRule.assertRowCellsDoNotOverlap("month_report_period_1_row_annual", 4)
        composeRule.rowTextNode("month_report_period_1_row_annual", "Annual leave")
            .assertTextFits("Annual leave", maxLines = 2)
        for (text in listOf("6.00", "14.00", "92.00")) {
            composeRule.rowTextNode("month_report_period_1_row_annual", text)
                .assertTextFits(text, maxLines = 1)
        }
        val labelNode = composeRule.onNodeWithTag(
            "month_report_period_1_row_annual_leave_type",
            useUnmergedTree = true,
        )
        val labelLayout = labelNode.assertTextFits("Annual leave", maxLines = 2)
        assertEquals(TextAlign.Start, labelLayout.layoutInput.style.textAlign)
        for ((cellTag, text) in listOf(
            "month_report_period_1_header_earned" to "Earned",
            "month_report_period_1_row_annual_earned" to "6.00",
            "month_report_period_1_row_annual_at_close" to "92.00",
        )) {
            val node = composeRule.onNodeWithTag(cellTag, useUnmergedTree = true)
            val layout = node.assertTextFits(text, maxLines = 2)
            val bounds = node.fetchSemanticsNode().boundsInRoot
            assertTrue(
                "the line extent of \"$text\" must stay inside its cell " +
                    "(${layout.size.width} px vs ${bounds.width} px)",
                layout.size.width <= bounds.width + 1f,
            )
            assertEquals(
                "every character of \"$text\" must be consumed",
                text.length,
                layout.getLineEnd(layout.lineCount - 1),
            )
            assertEquals(TextAlign.End, layout.layoutInput.style.textAlign)
            assertEquals(
                "the figure font size drifted from bodyMedium",
                labelLayout.layoutInput.style.fontSize,
                layout.layoutInput.style.fontSize,
            )
        }
        val annualCellBounds = listOf("leave_type", "earned", "used", "at_close").associateWith { columnId ->
            cellBounds("month_report_period_1_row_annual_$columnId")
        }
        // The sick row: four nonoverlapping cells, one-line figures.
        composeRule.onNodeWithTag("month_report_period_1_row_sick").performScrollTo()
        composeRule.assertRowCellsDoNotOverlap("month_report_period_1_row_sick", 4)
        composeRule.rowTextNode("month_report_period_1_row_sick", "Sick leave")
            .assertTextFits("Sick leave", maxLines = 2)
        for (text in listOf("4.00", "0.00", "24.00")) {
            composeRule.rowTextNode("month_report_period_1_row_sick", text)
                .assertTextFits(text, maxLines = 1)
        }
        // The longest fixture labels stay on at most two lines.
        composeRule.onNodeWithTag("month_report_period_1_row_admin").performScrollTo()
        composeRule.rowTextNode("month_report_period_1_row_admin", "Administrative leave")
            .assertTextFits("Administrative leave", maxLines = 2)
        composeRule.onNodeWithTag("month_report_period_1_row_ppl").performScrollTo()
        composeRule.rowTextNode("month_report_period_1_row_ppl", "Paid parental leave")
            .assertTextFits("Paid parental leave", maxLines = 2)
        // Common column starts/ends within 1 px: header vs body cells in
        // period 1, and the annual rows across periods. Only the X edges
        // are compared because the rows were inspected at different scroll
        // positions (vertical scrolling moves Y, never X).
        for (columnId in listOf("leave_type", "earned", "used", "at_close")) {
            val header = headerCellBounds.getValue(columnId)
            val annual = annualCellBounds.getValue(columnId)
            assertColumnEdges(header, annual, "period 1 header/body $columnId")
            composeRule.onNodeWithTag("month_report_period_2_row_annual").performScrollTo()
            val annualPeriod2 = cellBounds("month_report_period_2_row_annual_$columnId")
            assertColumnEdges(annual, annualPeriod2, "annual rows across periods $columnId")
        }
        // No horizontal scroll affordance on any fixture grid at the
        // reference size in this orientation.
        assertNoHorizontalScrollAffordance()
        // Frame a header and the annual row for the visual review, named by
        // the actual orientation.
        composeRule.onNodeWithTag(period1Header).performScrollTo()
        composeRule.waitForIdle()
        capture(if (isLandscape()) "month-report-january-landscape" else "month-report-january-portrait")
    }

    // ------------------------------------------------------------------
    // I145-04: width pressure - the real MonthReportBody with wide values
    // at the reference size, and the deliberate pan at the 2.0 font scale.
    // ------------------------------------------------------------------

    /** The inline stress fixture: 1234.567 tokens and the long admin label. */
    private fun stressResult(): MonthReportResult = MonthReportResult(
        year = 2026,
        month = 1,
        periods = listOf(
            MonthPeriod(
                number = null,
                start = LocalDate.parse("2026-01-11"),
                end = LocalDate.parse("2026-01-24"),
                payday = null,
                earned = mapOf("admin" to 1234.567),
                used = mapOf("admin" to 1234.567),
                close = mapOf("admin" to -1234.567, "annual" to 0.0),
            ),
        ),
        today = mapOf("admin" to 1234.567),
    )

    /** The production MonthReportBody in a portrait-width scroller host. */
    private fun setBodyContent(result: MonthReportResult, fontScale: Float) {
        composeRule.setContent {
            val current = LocalDensity.current
            CompositionLocalProvider(
                LocalDensity provides Density(current.density, fontScale = fontScale),
            ) {
                UseOrLoseTheme {
                    Column(
                        modifier = Modifier
                            .fillMaxSize()
                            .verticalScroll(rememberScrollState())
                            .padding(horizontal = 16.dp),
                    ) {
                        MonthReportBody(result)
                    }
                }
            }
        }
        composeRule.waitForIdle()
    }

    @ColumnSanity
    @Test
    fun monthReportStressValuesFitReferencePortrait() {
        setBodyContent(stressResult(), fontScale = 1f)
        // Card chrome, including the Payday dash for the null payday.
        composeRule.onNodeWithText("Pay period 1").assertIsDisplayed()
        composeRule.onNodeWithText("Payday \u2014").assertTextFits("Payday \u2014", maxLines = 1)
        // The wide tokens render at two decimals in their exact cells (the
        // two identical "1234.57" cells share a row, so the tags pick each).
        composeRule.onNodeWithTag("month_report_period_1_row_admin_earned", useUnmergedTree = true)
            .assertTextFits("1234.57", maxLines = 1)
        composeRule.onNodeWithTag("month_report_period_1_row_admin_used", useUnmergedTree = true)
            .assertTextFits("1234.57", maxLines = 1)
        composeRule.onNodeWithTag("month_report_period_1_row_admin_at_close", useUnmergedTree = true)
            .assertTextFits("-1234.57", maxLines = 1)
        // The absent earned/used values fall back to 0.00 in the annual row.
        composeRule.onNodeWithTag("month_report_period_1_row_annual_earned", useUnmergedTree = true)
            .assertTextFits("0.00", maxLines = 1)
        composeRule.onNodeWithTag("month_report_period_1_row_annual_used", useUnmergedTree = true)
            .assertTextFits("0.00", maxLines = 1)
        composeRule.onNodeWithTag("month_report_period_1_row_annual_at_close", useUnmergedTree = true)
            .assertTextFits("0.00", maxLines = 1)
        // The long admin label wraps to two readable lines, not a character
        // stack, and the figure cells keep the bodyMedium size.
        val labelLayout = composeRule.onNodeWithTag(
            "month_report_period_1_row_admin_leave_type",
            useUnmergedTree = true,
        ).assertTextFits("Administrative leave", maxLines = 2)
        assertEquals("the admin label must wrap to exactly two lines", 2, labelLayout.lineCount)
        val valueLayout = composeRule.onNodeWithTag(
            "month_report_period_1_row_admin_at_close",
            useUnmergedTree = true,
        ).assertTextFits("-1234.57", maxLines = 1)
        assertEquals(
            "the wide figure must keep the bodyMedium font size",
            labelLayout.layoutInput.style.fontSize,
            valueLayout.layoutInput.style.fontSize,
        )
        assertEquals(TextAlign.End, valueLayout.layoutInput.style.textAlign)
        // Today shows the wide balance with its " h" suffix.
        composeRule.onNodeWithTag("month_report_today_row_admin_balance")
            .performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("month_report_today_row_admin_balance", useUnmergedTree = true)
            .assertTextFits("1234.57 h", maxLines = 1)
        // Both grids fit at the reference size: no hint, no scroller.
        assertNoHorizontalScrollAffordance()
        // The spoken description carries the full amount and units exactly
        // once (no second "h" for Today's already-suffixed value).
        val closeCell = composeRule.onNodeWithTag("month_report_period_1_row_admin_at_close")
            .fetchSemanticsNode()
        assertEquals(
            "Administrative leave, At Close: -1234.57 hours",
            closeCell.config.getOrNull(SemanticsProperties.ContentDescription)?.joinToString(),
        )
        val todayCell = composeRule.onNodeWithTag("month_report_today_row_admin_balance")
            .fetchSemanticsNode()
        assertEquals(
            "Administrative leave, Balance: 1234.57 hours",
            todayCell.config.getOrNull(SemanticsProperties.ContentDescription)?.joinToString(),
        )
        // The accessibility tree for the TalkBack announcement review.
        device.dumpWindowHierarchy(
            File(context.filesDir, "qa/I145/month-report-stress-window.xml"),
        )
    }

    @ColumnSanity
    @Test
    fun monthReportLargeTextPansHeaderAndRowsTogether() {
        setBodyContent(stressResult(), fontScale = 2f)
        val scrollTag = "month_report_period_1_scroll"
        // The overflow affordance: the hint above the period grid and the
        // scroller itself, carrying the native horizontal scroll action.
        composeRule.onNode(
            hasText("Scroll sideways to see all columns.") and
                hasAnyAncestor(hasTestTag("month_report_period_1")),
        ).assertIsDisplayed()
        composeRule.onNodeWithTag(scrollTag).assertIsDisplayed()
        val scrollNode = composeRule.onNodeWithTag(scrollTag).fetchSemanticsNode()
        assertTrue(
            "the overflowing grid must expose the native scroll action",
            scrollNode.config.getOrNull(SemanticsActions.ScrollBy) != null,
        )
        // The card metadata stays put: its left edge must not move with the
        // pan (checked again after reaching the far end).
        val spanLeft = composeRule.onNodeWithText("Jan 11 \u2192 Jan 24")
            .fetchSemanticsNode().boundsInRoot.left
        val paydayLeft = composeRule.onNodeWithText("Payday \u2014")
            .fetchSemanticsNode().boundsInRoot.left
        capture("month-report-large-start")
        // Scroll the grid to its far end.
        val scroller = composeRule.onNodeWithTag(scrollTag)
        val viewport = scrollNode.boundsInRoot
        var settled = false
        repeat(8) {
            scroller.performTouchInput { swipeLeft(durationMillis = 300) }
            composeRule.waitForIdle()
            val closeCell = cellBounds("month_report_period_1_row_admin_at_close")
            if (closeCell.right <= viewport.right + 1f) {
                settled = true
            }
        }
        assertTrue("the At Close column never reached the viewport's far edge", settled)
        // At Close and -1234.57 are FULLY in view and aligned at the far end.
        val headerCell = cellBounds("month_report_period_1_header_at_close")
        val closeCell = cellBounds("month_report_period_1_row_admin_at_close")
        assertTrue(
            "the At Close header must be fully inside the viewport",
            headerCell.left >= viewport.left - 1f && headerCell.right <= viewport.right + 1f,
        )
        assertTrue(
            "the -1234.57 cell must be fully inside the viewport",
            closeCell.left >= viewport.left - 1f && closeCell.right <= viewport.right + 1f,
        )
        assertTrue(
            "header and value must share the At Close column edge at the far end",
            Math.abs(headerCell.right - closeCell.right) <= 1f,
        )
        // No shrinking, ellipsis or clipping inside the numeric cells, and
        // no auto-fit: the figure size equals the label cell's bodyMedium.
        val labelLayout = composeRule.onNodeWithTag(
            "month_report_period_1_row_admin_leave_type",
            useUnmergedTree = true,
        ).assertTextFits("Administrative leave", maxLines = 8)
        val closeLayout = composeRule.onNodeWithTag(
            "month_report_period_1_row_admin_at_close",
            useUnmergedTree = true,
        ).assertTextFits("-1234.57", maxLines = 1)
        assertEquals(
            "the numeric cell must not shrink below the label's bodyMedium size",
            labelLayout.layoutInput.style.fontSize,
            closeLayout.layoutInput.style.fontSize,
        )
        // The card metadata kept its X position through the pan.
        assertEquals(
            "the card span must not pan with the grid",
            spanLeft,
            composeRule.onNodeWithText("Jan 11 \u2192 Jan 24").fetchSemanticsNode().boundsInRoot.left,
            1f,
        )
        assertEquals(
            "the card payday line must not pan with the grid",
            paydayLeft,
            composeRule.onNodeWithText("Payday \u2014").fetchSemanticsNode().boundsInRoot.left,
            1f,
        )
        // The accessibility tree at the far end: the grid stays a
        // scrollable region (native scroll action) while the metadata
        // does not pan.
        device.dumpWindowHierarchy(
            File(context.filesDir, "qa/I145/month-report-large-end-window.xml"),
        )
        capture("month-report-large-end")
        // Scroll back to reach the full label again.
        repeat(8) {
            scroller.performTouchInput { swipeRight(durationMillis = 300) }
            composeRule.waitForIdle()
        }
        val labelCell = cellBounds("month_report_period_1_row_admin_leave_type")
        assertTrue(
            "the full label must be reachable at the grid's start again",
            labelCell.left >= viewport.left - 1f && labelCell.right <= viewport.right + 1f,
        )
        // Continue vertically to Today: its figures remain reachable (the
        // brief does not require Today itself to overflow at this scale).
        composeRule.onNodeWithTag("month_report_today_row_admin_balance")
            .performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("month_report_today_row_admin_balance", useUnmergedTree = true)
            .assertTextFits("1234.57 h", maxLines = 1)
    }

    // ------------------------------------------------------------------
    // I145-05: month switching, year pay-period numbers and rotation.
    // ------------------------------------------------------------------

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
        // The newly loaded February table header renders under the first card.
        composeRule.waitUntil(15_000) {
            composeRule.onAllNodesWithTag("month_report_period_1_header_earned")
                .fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("month_report_period_1_header").performScrollTo().assertIsDisplayed()
        composeRule.rowTextNode("month_report_period_1_header", "Earned").assertIsDisplayed()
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
        // Period 4 is February's second card; its span/payday sit on their
        // own lines with the table headers underneath. Scrolling the table
        // header into view frames the metadata above it.
        val period4 = hasAnyAncestor(hasTestTag("month_report_period_2"))
        composeRule.onNodeWithTag("month_report_period_2_header").performScrollTo().assertIsDisplayed()
        composeRule.onNode(hasText("Feb 22 \u2192 Mar 7") and period4).assertIsDisplayed()
        composeRule.onNode(hasText("Payday Mar 13") and period4).assertIsDisplayed()
        composeRule.rowTextNode("month_report_period_2_header", "Earned")
            .assertTextFits("Earned", maxLines = 2)
        // Window evidence for the visual review of the corrected headings.
        capture("issue58-month-report-february-periods")
    }

    // ------------------------------------------------------------------
    // I145-06: the Sharesheet handoff, kept last (z-prefix): the real
    // chooser backgrounds the host activity, so these tests never touch
    // the app UI again afterwards.
    // ------------------------------------------------------------------

    @Test
    fun zMonthReportSharePngWritesTheSharedRendererBytes() {
        val storeBefore = storeSnapshot()
        val namesBefore = shareFiles("png").map { it.name }.toSet()
        setAppContent()
        openMonthReport()
        composeRule.onNodeWithTag("month_report_share").performClick()
        composeRule.onNodeWithText("Share as PNG").performClick()
        device.wait(Until.hasObject(By.text("Share the report")), 15_000)
        device.pressBack()
        // Hash the NEW attachment (not the first UUID-sorted cache entry)
        // and require exactly one new file.
        val newPngs = shareFiles("png").filter { it.name !in namesBefore }
        assertEquals("expected exactly one new PNG attachment", 1, newPngs.size)
        // The exact month-1920 shared-renderer bytes (desktop golden).
        assertEquals(
            "c4dc039285f29dedff0fd98aa4f308e5118277cd9a57e91c43548479e16924dd",
            sha256(newPngs.first()),
        )
        // Sharing never touches the store.
        val storeAfter = storeSnapshot()
        assertEquals(storeBefore.generationId, storeAfter.generationId)
        assertEquals(storeBefore.files, storeAfter.files)
    }

    @Test
    fun zMonthReportSharePdfOpensTheSharesheet() {
        val storeBefore = storeSnapshot()
        val namesBefore = shareFiles("pdf").map { it.name }.toSet()
        setAppContent()
        openMonthReport()
        composeRule.onNodeWithTag("month_report_share").performClick()
        composeRule.onNodeWithText("Share as PDF").performClick()
        // One tap opens the native Sharesheet with the rendered attachment.
        val chooser = device.wait(Until.hasObject(By.text("Share the report")), 15_000)
        assert(chooser != null) { "The Sharesheet did not open." }
        device.pressBack()
        val newPdfs = shareFiles("pdf").filter { it.name !in namesBefore }
        assertEquals("expected exactly one new PDF attachment", 1, newPdfs.size)
        // The January / fixed-Today calendar-pdf golden
        // (tests/goldens/renderer/manifest.json).
        assertEquals(
            "6046b9053e2a5b802023f79c0d55cf3c2bd1411a46a96fb4d282b2e50065ce77",
            sha256(newPdfs.first()),
        )
        val storeAfter = storeSnapshot()
        assertEquals(storeBefore.generationId, storeAfter.generationId)
        assertEquals(storeBefore.files, storeAfter.files)
    }
}
