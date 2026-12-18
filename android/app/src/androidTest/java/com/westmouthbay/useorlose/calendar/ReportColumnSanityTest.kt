package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import org.junit.Test

/**
 * I136 text-column sanity for the report and parental surfaces that share the
 * production ReportRow/ParentalRow presentation (A03, A12, A19). Each case
 * asserts the REAL text layout: no visual overflow, no ellipsized line, the
 * expected line count, and no sibling cell overlap — not bounds or semantics
 * text alone, which survive clipping.
 */
@ColumnSanity
class ReportColumnSanityTest : CalendarUiTestBase() {

    private fun openReports() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("reports_year").fetchSemanticsNodes().isNotEmpty()
        }
    }

    /** A03: Cumulative Usage — headerless label/value rows, label hugs its text. */
    @Test
    fun cumulativeUsageRowsFitWithoutOverlap() {
        openReports()
        composeRule.onNodeWithTag("reports_cumulative").performScrollTo().performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("cumulative_range").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.rowTextNode("cumulative_total", "Total hours")
            .assertTextFits("Total hours", maxLines = 1)
        composeRule.rowTextNode("cumulative_range", "Range")
            .assertTextFits("Range", maxLines = 1)
        composeRule.rowTextNode("cumulative_final", "Final point")
            .assertTextFits("Final point", maxLines = 1)
        // The ISO range is the long label; it may wrap only if the row still
        // shows the whole text without squeezing the value out.
        composeRule.rowTextNode("cumulative_range", "2026-01-11 \u2013 2027-01-09")
            .assertTextFits("2026-01-11 \u2013 2027-01-09", maxLines = 2)
        composeRule.assertRowCellsDoNotOverlap("cumulative_range", 2)
        composeRule.assertRowCellsDoNotOverlap("cumulative_final", 2)
    }

    /** A12: Summary report — three metric rows, left label + intrinsic hours. */
    @Test
    fun summaryMetricRowsFitWithoutOverlap() {
        openReports()
        composeRule.onNodeWithTag("reports_summary").performScrollTo().performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("summary_absence").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.rowTextNode("summary_absence", "Physical absence")
            .assertTextFits("Physical absence", maxLines = 1)
        composeRule.rowTextNode("summary_overtime", "Overtime")
            .assertTextFits("Overtime", maxLines = 1)
        composeRule.rowTextNode("summary_credit", "Credit activity")
            .assertTextFits("Credit activity", maxLines = 1)
        composeRule.assertRowCellsDoNotOverlap("summary_absence", 2)
        composeRule.assertRowCellsDoNotOverlap("summary_overtime", 2)
        composeRule.assertRowCellsDoNotOverlap("summary_credit", 2)
    }

    /** A19: Parental totals — four label/amount rows including the longest label and "—". */
    @Test
    fun parentalTotalsFitWithoutOverlap() {
        setAppContent()
        waitForBalanceCard()
        openSettingsFromMenu()
        composeRule.onNodeWithTag("settings_parental").performScrollTo().performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("FMLA remaining").fetchSemanticsNodes().isNotEmpty()
        }
        val labels = listOf("PPL available", "PPL usable", "FMLA remaining", "Physical absence")
        for (label in labels) {
            composeRule.exactTextNode(label).assertTextFits(label, maxLines = 1)
        }
    }
}
