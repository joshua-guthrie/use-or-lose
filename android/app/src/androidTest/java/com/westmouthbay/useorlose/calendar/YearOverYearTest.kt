package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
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
 * fixture clock pins to 2026-01-16.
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

    @Test
    fun comparisonShowsNineteenAndTwentyEightHoursForFebTwentyNine() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Month report").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Month report").assertIsDisplayed()
        composeRule.onNodeWithTag("reports_yoy").performClick()
        // The default comparison is the fixture clock's today (2026-01-16);
        // drive the selectors to Feb 29 for the clamped 19 h / 28 h pin.
        composeRule.waitUntil(15_000) {
            composeRule.onAllNodesWithTag("yoy_row_2024").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("yoy_month").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("February").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("February").performClick()
        composeRule.onNodeWithTag("yoy_day").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("29").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onAllNodesWithText("29").onFirst().performClick()
        composeRule.onNodeWithTag("yoy_row_2024").performScrollTo()
        composeRule.waitUntil(30_000) {
            composeRule.onAllNodesWithText("19.00 h", substring = true).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("19.00 h", substring = true).assertIsDisplayed()
        composeRule.onNodeWithTag("yoy_row_2025").performScrollTo()
        composeRule.waitUntil(30_000) {
            composeRule.onAllNodesWithText("28.00 h", substring = true).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("28.00 h", substring = true).assertIsDisplayed()
    }

    @Test
    fun defaultComparisonIsTheFixtureClockToday() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Month report").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Month report").assertIsDisplayed()
        composeRule.onNodeWithTag("reports_yoy").performClick()
        // The default is today's date (issue #57): the frozen fixture clock
        // pins Jan 16, 2026, so annual shows 20 h in 2024 and 30 h in 2025.
        composeRule.waitUntil(15_000) {
            composeRule.onAllNodesWithTag("yoy_row_2024").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("yoy_row_2024").performScrollTo()
        composeRule.waitUntil(30_000) {
            composeRule.onAllNodesWithText("2024 \u00b7 2024-01-16 \u00b7 20.00 h", substring = true)
                .fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("2024 \u00b7 2024-01-16 \u00b7 20.00 h", substring = true).assertIsDisplayed()
        composeRule.onNodeWithTag("yoy_row_2025").performScrollTo()
        composeRule.waitUntil(30_000) {
            composeRule.onAllNodesWithText("2025 \u00b7 2025-01-16 \u00b7 30.00 h", substring = true)
                .fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("2025 \u00b7 2025-01-16 \u00b7 30.00 h", substring = true).assertIsDisplayed()
        // The month and day selectors show today, not the old Feb 29.
        composeRule.onNodeWithText("January").assertIsDisplayed()
        composeRule.onNodeWithText("16").assertIsDisplayed()
    }

    @Test
    fun changingTheCategoryUpdatesTheValues() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Month report").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Month report").assertIsDisplayed()
        composeRule.onNodeWithTag("reports_yoy").performClick()
        composeRule.waitUntil(15_000) {
            composeRule.onAllNodesWithTag("yoy_row_2024").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onAllNodesWithText("Leave Category").onFirst().assertIsDisplayed()
        composeRule.onNodeWithTag("yoy_category").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Sick leave").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Sick leave").performClick()
        // Sick has zero opening and zero use in both years: 0 h rows on the
        // default day (the fixture clock's today, Jan 16).
        composeRule.waitUntil(30_000) {
            composeRule.onAllNodesWithText("2024 \u00b7 2024-01-16 \u00b7 0.00 h", substring = true)
                .fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("2024 \u00b7 2024-01-16 \u00b7 0.00 h", substring = true).assertIsDisplayed()
    }

    @Test
    fun categorySelectorOffersTheSevenApprovedCategoriesAndRetiresTheOldPair() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Month report").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("reports_yoy").performClick()
        composeRule.waitUntil(15_000) {
            composeRule.onAllNodesWithTag("yoy_row_2024").fetchSemanticsNodes().isNotEmpty()
        }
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
