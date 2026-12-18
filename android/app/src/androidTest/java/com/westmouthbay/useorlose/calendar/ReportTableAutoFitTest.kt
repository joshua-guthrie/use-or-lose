package com.westmouthbay.useorlose.calendar

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.SemanticsNode
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.unit.Density
import com.westmouthbay.useorlose.ui.UseOrLoseApp
import com.westmouthbay.useorlose.ui.theme.UseOrLoseTheme
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.abs

/**
 * Issue #127: the report tables auto-fit their data-cell font so every row
 * stays on ONE line at large text scales. The balance period-end table is
 * the reported case: at the 2.0 font scale the ISO date labels used to
 * word-wrap onto extra lines; now the font steps down until the text fits a
 * single line (never below the 10 sp readability floor, where the line
 * ellipsizes instead). Cells whose text already fits keep the base size, so
 * the default-scale table is unchanged.
 *
 * Follow-up: the label column yields to its text, so the full date stays
 * VISIBLE at the 2.0 scale instead of ellipsizing at the floor (the fixed
 * 88 dp column cannot hold the date at any size >= 10 sp there).
 *
 * The assertions compare cell heights only (the unmerged Text node
 * bounds), so they hold without parsing font sizes out of the semantics
 * tree. At the 2.0 scale the balance value ("92.00 h") still fits its wide
 * column at the base size, so its height is the table's reference "one base
 * line"; the date label must come out NO TALLER than that reference after
 * the fit (a wrapped label stands at least two base lines tall, so it fails
 * the comparison on the old code). The label must also stay well above the
 * floor line: an ellipsized-at-the-floor label renders at ~0.72 of the base
 * line at this scale (Android's non-linear font scaling dampens large sizes
 * more), while a fully-visible fitted label stays above 0.92 of it — so a
 * sub-0.92 label means the text never fitted and is ellipsizing.
 */
class ReportTableAutoFitTest : CalendarUiTestBase() {

    override fun captureDirectory(): String = "qa/I127"

    /** The first balance-table row from the pinned 2026 calendar fixture. */
    private val firstPeriodEnd = "2026-01-24"
    private val firstBalance = "92.00 h"

    /** The bodyLarge line height in sp (Material 3 default). */
    private val baseLineHeightSp = 24f

    private fun setAppContentAtFontScale(scale: Float) {
        composeRule.setContent {
            val current = LocalDensity.current
            CompositionLocalProvider(
                LocalDensity provides Density(current.density, fontScale = scale),
            ) {
                UseOrLoseTheme {
                    UseOrLoseApp(dependencies)
                }
            }
        }
    }

    /** Open the balance report and wait for the table's first row. */
    private fun openBalanceReport() {
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Month report").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("reports_balance").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("report_png").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText(firstPeriodEnd, useUnmergedTree = true)
                .fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.waitForIdle()
    }

    /**
     * The unmerged Text node for one cell string (exact match: the table
     * cells are the only nodes carrying exactly this text), scrolled fully
     * into view first so the pane's fold cannot clip the measured bounds.
     */
    private fun cellNode(text: String): SemanticsNode {
        val node = composeRule.onNodeWithText(text, substring = false, useUnmergedTree = true)
        runCatching { node.performScrollTo() }
        composeRule.waitForIdle()
        return node.fetchSemanticsNode()
    }

    /**
     * The node's rendered text height in pixels. `boundsInRoot` measures the
     * text content itself (the cell's vertical padding sits outside it), so
     * the numbers compare cleanly across the old and new cell structure.
     */
    private fun SemanticsNode.heightPx(): Float = boundsInRoot.height

    /** One line of bodyLarge at the base size, in px at [fontScale]. */
    private fun baseLinePx(fontScale: Float): Float =
        baseLineHeightSp * fontScale * composeRule.density.density

    @Test
    fun captureBalanceTableLargeText() {
        // Evidence capture for the image-agent before/after review.
        setAppContentAtFontScale(2f)
        openBalanceReport()
        capture("reports-balance-large-text")
    }

    @Test
    fun balanceRowsFitOnOneLineAtLargeTextScale() {
        setAppContentAtFontScale(2f)
        openBalanceReport()
        // The date label is the overflow-prone cell: at the 2.0 scale its
        // base 16 sp text is far wider than the fixed 88 dp column, so the
        // label column yields and the text fits on a single line. The
        // balance value keeps the base size and is this row's reference
        // line; the label must be NO TALLER than it (on the old code the
        // label wrapped to two base lines and stood 2x taller).
        val labelHeight = cellNode(firstPeriodEnd).heightPx()
        val valueHeight = cellNode(firstBalance).heightPx()
        assertTrue(
            "the date label must fit on one line, no taller than the base-size " +
                "value cell (label $labelHeight vs value $valueHeight): it still wraps",
            labelHeight <= valueHeight + 1f,
        )
        // No ellipsis: the label must sit well above the floor line. An
        // ellipsized-at-the-floor label renders at ~0.72 of the base line
        // at this scale; a fully-visible fitted label stays above 0.92.
        assertTrue(
            "the full date must be visible, not ellipsized at the 10 sp floor " +
                "(label $labelHeight vs 0.92 x value ${valueHeight * 0.92f})",
            labelHeight >= valueHeight * 0.92f,
        )
    }

    @Test
    fun balanceCellsKeepTheBaseFontAtDefaultScale() {
        // The "no visual change when it already fits" guard: at the default
        // scale every cell keeps its base size, so both cells measure one
        // 24 sp line exactly.
        setAppContentAtFontScale(1f)
        openBalanceReport()
        val labelHeight = cellNode(firstPeriodEnd).heightPx()
        val valueHeight = cellNode(firstBalance).heightPx()
        assertTrue(
            "default-scale date label must keep the base line height " +
                "(height $labelHeight vs base ${baseLinePx(1f)})",
            abs(labelHeight - baseLinePx(1f)) <= baseLinePx(1f) * 0.03f,
        )
        assertTrue(
            "default-scale balance value must keep the base line height " +
                "(height $valueHeight vs base ${baseLinePx(1f)})",
            abs(valueHeight - baseLinePx(1f)) <= baseLinePx(1f) * 0.03f,
        )
        // Regression guard for the row stacking: the header + rows must
        // stack vertically in a Column. An accidental Box around the table
        // content overlaps every row at one y (issue #127 follow-up).
        val firstTop = cellNode(firstPeriodEnd).boundsInRoot.top
        val lastTop = cellNode("2027-01-09").boundsInRoot.top
        assertTrue(
            "the table rows must stack vertically, not overlap " +
                "(first row top $firstTop vs last row top $lastTop)",
            lastTop > firstTop + 30f,
        )
    }

    @ColumnSanity
    @Test
    fun balanceRowsLayOutWithoutEllipsisAtDefaultScale() {
        setAppContentAtFontScale(1f)
        openBalanceReport()
        composeRule.onNodeWithText(firstPeriodEnd, substring = false, useUnmergedTree = true)
            .assertTextFits(firstPeriodEnd, maxLines = 1, minFontSp = 10f)
        composeRule.onNodeWithText(firstBalance, substring = false, useUnmergedTree = true)
            .assertTextFits(firstBalance, maxLines = 1)
        assertCellsDoNotOverlap(
            composeRule.onNodeWithText(firstPeriodEnd, substring = false, useUnmergedTree = true),
            composeRule.onNodeWithText(firstBalance, substring = false, useUnmergedTree = true),
            "balance row",
        )
    }

    @ColumnSanity
    @Test
    fun balanceRowsLayOutWithoutEllipsisAtLargeTextScale() {
        setAppContentAtFontScale(2f)
        openBalanceReport()
        composeRule.onNodeWithText(firstPeriodEnd, substring = false, useUnmergedTree = true)
            .assertTextFits(firstPeriodEnd, maxLines = 1, minFontSp = 10f)
        composeRule.onNodeWithText(firstBalance, substring = false, useUnmergedTree = true)
            .assertTextFits(firstBalance, maxLines = 1)
    }
}
