package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.io.FileInputStream

/**
 * Coordinator diagnostic (not part of the I184 record): replicate the
 * failing changingTheSelectedYearNeverShowsThePriorHeadline sequence and
 * dump the real window contents (UiAutomator hierarchy) so the 2027 Summary
 * state is visible as device evidence. Deleted after the triage.
 */
class Summary2027DebugTest : CalendarUiTestBase() {

    override fun captureDirectory(): String = "qa/I184-debug"

    @Before
    fun addASecondYear() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        val ledger = """
            {
              "schema_version": 1,
              "leave_year": 2027,
              "leave_year_start": "2027-01-10",
              "leave_year_end": "2028-01-08",
              "starting_balances": {"annual": 50.0},
              "carryover_from_previous_year": {},
              "pay_periods": [],
              "transactions": []
            }
        """.trimIndent()
        runBlocking {
            val opened = coordinator.open()
            assertTrue(opened is OpenResult.Ready)
            val snapshot = (opened as OpenResult.Ready).snapshot
            val candidate = StoreCandidate(snapshot.files)
                .put("leave_years/2027.json", ledger)
            val published = coordinator.publish(candidate, snapshot.generationId, "summary-second-year")
            assertTrue(published is com.westmouthbay.useorlose.storage.PublishResult.Published)
        }
    }

    private fun printlnChunked(prefix: String, text: String) {
        text.chunked(3000).forEach { println(prefix + it) }
    }

    @Test
    fun dumpWhatThe2027SummaryShowsAfterBack() {
        setAppContent()
        waitForBalanceCard()

        // The failing test's exact first half: open the 2026 Summary.
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("reports_year").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("reports_summary").performScrollTo().performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("summary_taken_through_today").fetchSemanticsNodes().isNotEmpty()
        }
        println("SUMMARY2027DBG summary-2026-shown")

        pressBack()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("reports_year").fetchSemanticsNodes().isNotEmpty()
        }
        println("SUMMARY2027DBG back-on-list")

        composeRule.onNodeWithTag("reports_year").performClick()
        composeRule.onNodeWithText("2027").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Year 2027", substring = true).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.waitForIdle()
        println("SUMMARY2027DBG year-2027-selected")

        composeRule.onNodeWithTag("reports_summary").performScrollTo().performClick()
        println("SUMMARY2027DBG summary-clicked")

        val rowCount = runCatching {
            composeRule.waitUntil(20_000) {
                composeRule.onAllNodesWithTag("summary_taken_through_today").fetchSemanticsNodes().isNotEmpty()
            }
            composeRule.onAllNodesWithTag("summary_taken_through_today").fetchSemanticsNodes().size
        }.getOrDefault(-1)
        val unavailableCount = runCatching {
            composeRule.onAllNodesWithTag("summary_unavailable").fetchSemanticsNodes().size
        }.getOrDefault(-1)
        println("SUMMARY2027DBG row-count=$rowCount unavailable-count=$unavailableCount")

        Thread.sleep(1_500)
        dismissAnrDialogs()
        val pfd = InstrumentationRegistry.getInstrumentation().uiAutomation
            .executeShellCommand("uiautomator dump /sdcard/summary2027.xml && cat /sdcard/summary2027.xml")
        val text = readAll(pfd)
        printlnChunked("SUMMARY2027DBG WINDOW ", text)
        println("SUMMARY2027DBG done")
    }

    private fun readAll(fd: android.os.ParcelFileDescriptor): String {
        val input = FileInputStream(fd.fileDescriptor)
        return try {
            val out = ByteArrayOutputStream()
            val buffer = ByteArray(8192)
            while (true) {
                val n = input.read(buffer)
                if (n < 0) break
                out.write(buffer, 0, n)
            }
            out.toString(Charsets.UTF_8.name())
        } finally {
            runCatching { input.close() }
            runCatching { fd.close() }
        }
    }
}
