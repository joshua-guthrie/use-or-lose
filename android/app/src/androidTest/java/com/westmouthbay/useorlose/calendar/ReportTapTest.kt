package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.click
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.unit.width
import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.storage.StorePaths
import org.json.JSONArray
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.security.MessageDigest

/**
 * Row 8 tap wiring (T-REP-SEA-01 / T-REP-HEAT-01 / T-REP-CUM-01 patterns):
 * tapping a chart region opens the read-only contributor entries, Back
 * returns to the chart with the selected region highlighted, and no step
 * changes the ledger bytes.
 *
 * The end-to-end walk uses the two families whose committed hit-region
 * goldens give a deterministic tap target (balance and heatmap-year). The
 * seasonality, lifecycle, and cumulative mappings are pinned by the JVM
 * ReportTapMappingTest; every family shares the same tap layer here.
 */
class ReportTapTest : CalendarUiTestBase() {

    private fun regionWithKey(resourceName: String, key: String): Pair<Int, Int> {
        val text = checkNotNull(javaClass.classLoader?.getResource("renderer/hit_regions/$resourceName")) {
            "missing resource $resourceName"
        }.readText(Charsets.UTF_8)
        val array = JSONArray(text)
        for (index in 0 until array.length()) {
            val region = array.getJSONObject(index)
            if (region.getString("key") == key) {
                val x0 = region.getInt("x0")
                val y0 = region.getInt("y0")
                val x1 = region.getInt("x1")
                val y1 = region.getInt("y1")
                return (x0 + x1) / 2 to (y0 + y1) / 2
            }
        }
        error("region $key not found in $resourceName")
    }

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

    private fun openReportsAnd(reportTag: String) {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Month report").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag(reportTag).performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("report_png").fetchSemanticsNodes().isNotEmpty()
        }
    }

    /** Tap the chart at PNG-space (centerX, centerY) through the FillWidth scale. */
    private fun tapChart(bitmapWidth: Int, centerX: Int, centerY: Int) {
        composeRule.onNodeWithTag("report_png").performTouchInput {
            val scale = visibleSize.width / bitmapWidth.toFloat()
            click(Offset(centerX * scale, centerY * scale))
        }
    }

    private fun assertEntriesOpenedThenBackKeepsHighlight(expectedRowText: String) {
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("report_entries_back").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText(expectedRowText, substring = true).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText(expectedRowText, substring = true).assertIsDisplayed()
        composeRule.onNodeWithTag("report_entries_back").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("report_selected_region").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("report_selected_region").assertIsDisplayed()
    }

    @Test
    fun balanceTapOpensTheCategoryEntriesAndBackKeepsTheHighlight() {
        val before = ledgerHash()
        val (centerX, centerY) = regionWithKey("balance-annual.json", "period_end=2026-01-24")
        openReportsAnd("reports_balance")
        tapChart(bitmapWidth = 1610, centerX = centerX, centerY = centerY)
        // The fixture's first period carries one annual-use entry (8 h on Jan 13).
        assertEntriesOpenedThenBackKeepsHighlight("8.00 h")
        assertEquals(before, ledgerHash())
    }

    @Test
    fun heatmapYearTapOpensTheDaysEntriesAndBackKeepsTheHighlight() {
        val before = ledgerHash()
        val (centerX, centerY) = regionWithKey("heatmap-year.json", "date=2026-01-13")
        openReportsAnd("reports_heatmap")
        tapChart(bitmapWidth = 1610, centerX = centerX, centerY = centerY)
        // Jan 13 carries the fixture's pinned 8 h annual entry (T-REP-HEAT-01).
        assertEntriesOpenedThenBackKeepsHighlight("8.00 h")
        assertEquals(before, ledgerHash())
    }

    @Test
    fun heatmapTapOnAnEntrylessDayShowsTheExplicitEmptyState() {
        val before = ledgerHash()
        // Jan 11 is the leave-year opening day with no entries.
        val (centerX, centerY) = regionWithKey("heatmap-year.json", "date=2026-01-11")
        openReportsAnd("reports_heatmap")
        tapChart(bitmapWidth = 1610, centerX = centerX, centerY = centerY)
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("report_entries_empty").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("report_entries_empty").assertIsDisplayed()
        composeRule.onNodeWithTag("report_entries_back").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("report_selected_region").fetchSemanticsNodes().isNotEmpty()
        }
        assertEquals(before, ledgerHash())
    }
}
