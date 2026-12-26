package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assert
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.hasText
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
import java.nio.file.Files
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/**
 * CORE-001 on the device: the Summary screen renders the same labeled rows
 * the desktop Analytics shows — "Leave taken through today" as the
 * headline — with the pinned fixture values (10 taken, 7 scheduled, 17
 * full year, zero comp/credit/overtime) and the shared basis text, all
 * readable by accessibility services. No approval or confirmation wording
 * appears anywhere on the screen, and changing the selected year can never
 * show the prior year's headline.
 */
class LeaveTakenSummaryTest : CalendarUiTestBase() {

    override fun captureDirectory(): String = "qa/I184"

    private val labels = listOf(
        "Leave taken through today",
        "Scheduled after today",
        "Full leave year (includes scheduled leave)",
        "Comp used",
        "Travel comp used",
        "Religious comp used",
        "Credit used",
        "Credit earned",
        "Overtime worked",
    )

    @Before
    fun addOtherYears() {
        // P01 native coverage: 2025 is a CLOSED year at the frozen date
        // (its scheduled window is empty), 2027 is a FUTURE year (its taken
        // window is empty). Both must parse their JSON null window dates
        // cleanly on Android's org.json and render the rows.
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        val closed2025 = """
            {
              "schema_version": 1,
              "leave_year": 2025,
              "leave_year_start": "2025-01-12",
              "leave_year_end": "2026-01-10",
              "starting_balances": {"annual": 40.0},
              "carryover_from_previous_year": {},
              "pay_periods": [],
              "transactions": [
                {"id": "20250601-001", "date": "2025-06-01", "category": "annual",
                 "direction": "used", "hours": 8.0, "status": "approved", "source": "manual"}
              ]
            }
        """.trimIndent()
        val future2027 = """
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
                .put("leave_years/2025.json", closed2025)
                .put("leave_years/2027.json", future2027)
            val published = coordinator.publish(candidate, snapshot.generationId, "summary-other-years")
            assertTrue(published is com.westmouthbay.useorlose.storage.PublishResult.Published)
        }
    }

    private fun openSummary() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("reports_year").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("reports_summary").performScrollTo().performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("summary_taken_through_today").fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test
    fun summaryShowsTheSharedLabeledRowsAndTheirBasisText() {
        openSummary()

        for (label in labels) {
            composeRule.onAllNodesWithText(label).fetchSemanticsNodes().let { nodes ->
                assertTrue("label missing: $label", nodes.isNotEmpty())
            }
        }
        // The pinned fixture: 10 h through Jan 16, 7 h scheduled, 17 h total.
        composeRule.onAllNodesWithText("10.00 h").fetchSemanticsNodes().let { nodes ->
            assertTrue(nodes.isNotEmpty())
        }
        composeRule.onAllNodesWithText("7.00 h").fetchSemanticsNodes().let { nodes ->
            assertTrue(nodes.isNotEmpty())
        }
        composeRule.onAllNodesWithText("17.00 h").fetchSemanticsNodes().let { nodes ->
            assertTrue(nodes.isNotEmpty())
        }
        // The shared basis text with its inclusive dates.
        composeRule.onNodeWithTag("summary_taken_through_today_basis")
            .assert(hasText("2026-01-11 – 2026-01-16", substring = true))
        composeRule.onNodeWithTag("summary_taken_through_today_basis")
            .assert(hasText("Leave-year start through today", substring = true))
        composeRule.onNodeWithTag("summary_future_scheduled_basis")
            .assert(hasText("2026-01-17 – 2027-01-09", substring = true))

        // No approval or confirmation wording anywhere on the Summary.
        composeRule.onAllNodesWithText("approved", substring = true).assertCountEquals(0)
        composeRule.onAllNodesWithText("Approved", substring = true).assertCountEquals(0)
        composeRule.onAllNodesWithText("confirmed", substring = true).assertCountEquals(0)
        composeRule.onAllNodesWithText("Confirmed", substring = true).assertCountEquals(0)
    }

    private fun storeTree(): Map<String, String> {
        // Raw bytes, compared as per-file SHA-256 digests: text decoding can
        // mask byte-level corruption (encoding loss), so the immutability
        // baseline must be byte-exact.
        val digest = java.security.MessageDigest.getInstance("SHA-256")
        val dir = StorePaths.forContext(InstrumentationRegistry.getInstrumentation().targetContext)
        if (!dir.exists()) {
            return emptyMap()
        }
        return Files.walk(dir.toPath())
            .filter { Files.isRegularFile(it) }
            .toList()
            .associate {
                val bytes = Files.readAllBytes(it)
                val hash = digest.digest(bytes).joinToString("") { b -> "%02x".format(b) }
                it.toString() to hash
            }
    }

    @Test
    fun repeatedSummaryReadsLeaveTheStoreByteIdentical() {
        openSummary()
        val coordinator = StoreCoordinator(
            StorePaths.forContext(InstrumentationRegistry.getInstrumentation().targetContext)
        )
        val baselineId = runBlocking {
            val opened = coordinator.open()
            assertTrue(opened is OpenResult.Ready)
            (opened as OpenResult.Ready).snapshot.generationId
        }
        val baselineTree = storeTree()

        // Re-read the Summary twice: leave to the Reports list and reopen,
        // then once more, so every read path is exercised after the baseline.
        repeat(2) {
            pressBack()
            composeRule.onNodeWithTag("reports_summary").performScrollTo().performClick()
            composeRule.waitUntil(20_000) {
                composeRule.onAllNodesWithTag("summary_taken_through_today").fetchSemanticsNodes().isNotEmpty()
            }
        }

        val afterId = runBlocking {
            val opened = coordinator.open()
            assertTrue(opened is OpenResult.Ready)
            (opened as OpenResult.Ready).snapshot.generationId
        }
        assertEquals(baselineId, afterId)
        assertEquals(baselineTree, storeTree())
    }

    @Test
    fun changingTheSelectedYearNeverShowsThePriorHeadline() {
        openSummary()
        composeRule.onAllNodesWithText("10.00 h").fetchSemanticsNodes().let { nodes ->
            assertTrue(nodes.isNotEmpty())
        }

        // Back to the Reports list, switch to 2027, and reopen Summary.
        pressBack()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("reports_year").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("reports_year").performClick()
        composeRule.onNodeWithText("2027").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Year 2027", substring = true).fetchSemanticsNodes().isNotEmpty()
        }
        // Let the closing dropdown finish animating before tapping the row,
        // so the tap can never land on the menu overlay instead.
        composeRule.waitForIdle()
        composeRule.onNodeWithTag("reports_summary").performScrollTo().performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("summary_taken_through_today").fetchSemanticsNodes().isNotEmpty()
        }

        // The 2027 headline is the all-zero rows of the future year (its
        // taken window is empty and carries JSON null dates); the 2026
        // headline hours are gone, never shown for 2027.
        composeRule.onAllNodesWithText("Leave taken through today").fetchSemanticsNodes().let { nodes ->
            assertTrue(nodes.isNotEmpty())
        }
        composeRule.onAllNodesWithText("10.00 h").assertCountEquals(0)
        composeRule.onAllNodesWithText("7.00 h").assertCountEquals(0)
        composeRule.onAllNodesWithText("17.00 h").assertCountEquals(0)

        // P01 closed-year half: 2025 is a closed year at the frozen date —
        // its scheduled window is empty (null dates) while taken is 8 h.
        pressBack()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("reports_year").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("reports_year").performClick()
        composeRule.onNodeWithText("2025").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Year 2025", substring = true).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.waitForIdle()
        composeRule.onNodeWithTag("reports_summary").performScrollTo().performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("summary_taken_through_today").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onAllNodesWithText("8.00 h").fetchSemanticsNodes().let { nodes ->
            assertTrue(nodes.isNotEmpty())
        }
        // The closed year's scheduled row has no basis dates: the caption
        // renders the plain basis text, never a thrown parse.
        composeRule.onNodeWithTag("summary_future_scheduled_basis")
            .assert(
                hasText("Day after today through leave-year end, clipped to the selected year", substring = false),
            )
    }

    /** Fresh visual evidence; not a replacement for the raw golden checks. */
    @Test
    fun captureSummaryScreenEvidence() {
        openSummary()
        composeRule.waitForIdle()
        capture("summary-taken-through-today")
    }
}
