package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/**
 * I15 acceptance for the year-over-year comparison (T-REP-YOY-01): 19 h on
 * Feb 29 2024 and 28 h on Feb 28 2025, with the day clamped per year. The
 * screen's default day is the clock's today (issue #57), which the frozen
 * fixture clock pins to 2026-01-16. Issue #110: each row shows only the
 * full date and the hours (the year appears once, inside the date).
 */
class YearOverYearTest : CalendarUiTestBase() {

    override val importFixtureStore: Boolean = true

    @Before
    fun addTheTwoPriorYears() {
        // 2024 opens with 20 h annual and uses 1 h on Feb 29; 2025 opens
        // with 30 h and uses 2 h on Feb 28 (zero accrual in both). The years
        // join the active store as one published generation.
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        fun ledger(year: Int, opening: Double, usedOn: String, hours: Double): String = """
            {
              "schema_version": 1,
              "leave_year": $year,
              "leave_year_start": "$year-01-01",
              "leave_year_end": "$year-12-31",
              "starting_balances": {"annual": $opening},
              "carryover_from_previous_year": {},
              "pay_periods": [],
              "transactions": [
                {"id": "yoy-$year", "date": "$usedOn", "category": "annual",
                 "direction": "used", "hours": $hours, "status": "approved"}
              ]
            }
        """.trimIndent()
        runBlocking {
            val opened = coordinator.open()
            assertTrue(opened is OpenResult.Ready)
            val snapshot = (opened as OpenResult.Ready).snapshot
            val candidate = StoreCandidate(snapshot.files)
                .put("leave_years/2024.json", ledger(2024, 20.0, "2024-02-29", 1.0))
                .put("leave_years/2025.json", ledger(2025, 30.0, "2025-02-28", 2.0))
            val published = coordinator.publish(candidate, snapshot.generationId, "yoy-fixture")
            assertTrue(published is com.westmouthbay.useorlose.storage.PublishResult.Published)
        }
    }

    /** Wait until a text node exists AND is actually displayed on screen. */
    private fun waitForDisplayedText(text: String) {
        composeRule.waitUntil(30_000) {
            dismissAnrDialogs()
            runCatching {
                composeRule.onAllNodesWithText(text, substring = true)
                    .onFirst()
                    .assertIsDisplayed()
            }.isSuccess
        }
        composeRule.onAllNodesWithText(text, substring = true).onFirst().assertIsDisplayed()
    }

    /** Wait until the tagged selector chip shows the given merged text. */
    private fun waitForChipText(tag: String, text: String) {
        composeRule.waitUntil(30_000) {
            dismissAnrDialogs()
            runCatching {
                composeRule.onNode(hasTestTag(tag) and hasText(text, substring = true))
                    .assertIsDisplayed()
            }.isSuccess
        }
    }

    /**
     * Open the tagged selector's menu and pick the given item, repeating
     * until the chip itself shows the picked value. The menu is re-opened
     * only when it is closed, so a swallowed tap (ANR dialogs are common on
     * this RAM-constrained emulator) cannot toggle the menu shut via the
     * scrim.
     */
    private fun pickMenuItemUntilChipShows(tag: String, menuItemText: String, chipText: String) {
        composeRule.waitUntil(40_000) {
            dismissAnrDialogs()
            if (runCatching {
                    composeRule.onNode(hasTestTag(tag) and hasText(chipText, substring = true))
                        .assertExists()
                }.isSuccess
            ) {
                return@waitUntil true
            }
            if (composeRule.onAllNodesWithText(menuItemText).fetchSemanticsNodes().isEmpty()) {
                runCatching { composeRule.onNodeWithTag(tag).performClick() }
            }
            runCatching {
                composeRule.waitUntil(5_000) {
                    composeRule.onAllNodesWithText(menuItemText).fetchSemanticsNodes().isNotEmpty()
                }
            }
            runCatching {
                val item = composeRule.onAllNodesWithText(menuItemText).onFirst()
                // The day menu is 31 items tall, so the pick is often below
                // the popup's visible area: scroll it into view first.
                runCatching { item.performScrollTo() }
                item.performClick()
            }
            false
        }
        composeRule.onNode(hasTestTag(tag) and hasText(chipText, substring = true)).assertExists()
    }

    private fun openYoy() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Month report").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Month report").assertIsDisplayed()
        dismissAnrDialogs()
        composeRule.onNodeWithTag("reports_yoy").performClick()
        composeRule.waitUntil(15_000) {
            composeRule.onAllNodesWithTag("yoy_row_2024").fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test
    fun comparisonShowsNineteenAndTwentyEightHoursForFebTwentyNine() {
        openYoy()
        // The default comparison is the fixture clock's today (2026-01-16);
        // drive the selectors to Feb 29 for the clamped 19 h / 28 h pin.
        pickMenuItemUntilChipShows("yoy_month", "February", "February")
        pickMenuItemUntilChipShows("yoy_day", "29", "29")
        composeRule.onNodeWithTag("yoy_row_2024").performScrollTo()
        waitForDisplayedText("19.00 h")
        // Issue #110: the clamped full dates label each row (Feb 29 exists
        // only in 2024; 2025 and 2026 clamp to Feb 28).
        waitForDisplayedText("Feb 29, 2024")
        composeRule.onNodeWithTag("yoy_row_2025").performScrollTo()
        waitForDisplayedText("28.00 h")
        waitForDisplayedText("Feb 28, 2025")
    }

    @Test
    fun defaultComparisonIsTheFixtureClockToday() {
        openYoy()
        // The default is today's date (issue #57): the frozen fixture clock
        // pins Jan 16, 2026, so annual shows 20 h in 2024 and 30 h in 2025.
        composeRule.onNodeWithTag("yoy_row_2024").performScrollTo()
        // Issue #110: each row is only the full date and the hours - the
        // year appears once, inside the date; the old "2024 · 2024-01-16 ·
        // 20.00 h" string and the bare-year label are gone.
        waitForDisplayedText("Jan 16, 2024")
        waitForDisplayedText("20.00 h")
        composeRule.onNodeWithTag("yoy_row_2025").performScrollTo()
        waitForDisplayedText("Jan 16, 2025")
        waitForDisplayedText("30.00 h")
        // A15: the full-date label and its hours keep their text intact.
        composeRule.rowTextNode("yoy_row_2024", "Jan 16, 2024")
            .assertTextFits("Jan 16, 2024", maxLines = 1)
        composeRule.rowTextNode("yoy_row_2024", "20.00 h").assertTextFits("20.00 h", maxLines = 1)
        assertCellsDoNotOverlap(
            composeRule.rowTextNode("yoy_row_2024", "Jan 16, 2024"),
            composeRule.rowTextNode("yoy_row_2024", "20.00 h"),
            "year over year row",
        )
        composeRule.rowTextNode("yoy_row_2025", "Jan 16, 2025")
            .assertTextFits("Jan 16, 2025", maxLines = 1)
        assertTrue(
            "The old combined year · date · hours string is still rendered.",
            composeRule.onAllNodesWithText("2024 \u00b7 2024-01-16", substring = true).fetchSemanticsNodes().isEmpty(),
        )
        assertTrue(
            "A bare-year row label is still rendered.",
            composeRule.onAllNodesWithText("2024", substring = false).fetchSemanticsNodes().isEmpty(),
        )
        // The month and day selectors show today, not the old Feb 29. The
        // selector rows merge their label and value into one text list, so
        // match the chip node itself by its merged text.
        waitForChipText("yoy_month", "January")
        waitForChipText("yoy_day", "16")
    }

    @Test
    fun changingTheCategoryUpdatesTheValues() {
        openYoy()
        dismissAnrDialogs()
        composeRule.onAllNodesWithText("Leave Category").onFirst().assertIsDisplayed()
        pickMenuItemUntilChipShows("yoy_category", "Sick leave", "Sick leave")
        // Sick has zero opening and zero use in both years: 0 h rows on the
        // default day (the fixture clock's today, Jan 16). Issue #110: the
        // rows show the full date and the hours only.
        waitForDisplayedText("Jan 16, 2024")
        waitForDisplayedText("0.00 h")
        assertTrue(
            "The old combined year · date · hours string is still rendered.",
            composeRule.onAllNodesWithText("2024 \u00b7 2024-01-16", substring = true)
                .fetchSemanticsNodes().isEmpty(),
        )
    }

    @Test
    fun categorySelectorOffersTheSevenApprovedCategoriesAndRetiresTheOldPair() {
        openYoy()
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val seven = listOf(
            R.string.cat_annual_full,
            R.string.cat_sick_full,
            R.string.cat_overtime_full,
            R.string.cat_credit_full,
            R.string.cat_comp_full,
            R.string.cat_travel_comp_full,
            R.string.cat_time_off_award_full,
        ).map { context.getString(it) }
        // Each approved category is offered and loads rows for both years.
        for (label in seven) {
            dismissAnrDialogs()
            composeRule.onNodeWithTag("yoy_category").performClick()
            composeRule.waitUntil(20_000) {
                composeRule.onAllNodesWithText(label).fetchSemanticsNodes().isNotEmpty()
            }
            composeRule.onAllNodesWithText(label).onFirst().performClick()
            composeRule.waitUntil(30_000) {
                composeRule.onAllNodesWithTag("yoy_row_2024").fetchSemanticsNodes().isNotEmpty()
            }
            composeRule.onNodeWithTag("yoy_row_2024").assertIsDisplayed()
        }
        // The retired pair is gone from the menu.
        dismissAnrDialogs()
        composeRule.onNodeWithTag("yoy_category").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText(context.getString(R.string.cat_sick_full))
                .fetchSemanticsNodes().isNotEmpty()
        }
        val retiredLabels = listOf(
            R.string.cat_religious_comp_full,
            R.string.cat_restored_annual_full,
        ).map { context.getString(it) }
        for (label in retiredLabels) {
            assertTrue(
                "retired category $label is still offered",
                composeRule.onAllNodesWithText(label).fetchSemanticsNodes().isEmpty(),
            )
        }
    }
}
