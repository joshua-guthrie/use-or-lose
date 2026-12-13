package com.westmouthbay.useorlose.calendar

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.SemanticsNode
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.unit.Density
import com.westmouthbay.useorlose.ui.UseOrLoseApp
import com.westmouthbay.useorlose.ui.theme.UseOrLoseTheme
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Issue #127: the report tables auto-fit their data-cell font so every row
 * stays on ONE line at large text scales. The balance period-end table is
 * the reported case: at the 2.0 font scale the ISO date labels used to
 * word-wrap onto extra lines; now the font steps down until the text fits a
 * single line (never below the 10 sp readability floor, where the line
 * ellipsizes instead). Cells whose text already fits keep the base size, so
 * the default-scale table is unchanged.
 */
class ReportTableAutoFitTest : CalendarUiTestBase() {

    override fun captureDirectory(): String = "qa/I127"

    /** The first balance-table row from the pinned 2026 calendar fixture. */
    private val firstPeriodEnd = "2026-01-24"
    private val firstBalance = "92.0 h"

    /** The base bodyLarge size the table cells start from. */
    private val baseFontSizeSp = 16f

    /** The issue #127 readability floor. */
    private val minFontSizeSp = 10f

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

    /** The unmerged Text node for one cell string. */
    private fun cellNode(text: String): SemanticsNode =
        composeRule.onNodeWithText(text, useUnmergedTree = true).fetchSemanticsNode()

    /** The rendered font size (sp) of a Text node, read from its style span. */
    private fun SemanticsNode.fontSizeSp(): Float {
        val styled = config.getOrNull(SemanticsProperties.Text)?.firstOrNull()
            ?: error("text node has no semantics text: $this")
        val span = styled.spanStyles.firstOrNull() ?: error("text node has no style span")
        return span.item.fontSize.value
    }

    /** The node's rendered height in pixels. */
    private fun SemanticsNode.heightPx(): Float = boundsInRoot.height

    /**
     * One rendered line at [fontSizeSp] measures `fontSizeSp * 1.5` sp tall
     * (the bodyLarge line height); a wrapped cell at the base size would be
     * at least two of those. The bound is 2x the single-line height of the
     * node's OWN fitted size, which a one-line cell never approaches but any
     * wrapped cell at the base size exceeds.
     */
    private fun SemanticsNode.isSingleLineAt(fontSizeSp: Float, fontScale: Float): Boolean {
        val pxPerSp = composeRule.density.density * fontScale
        val fontSizePx = fontSizeSp * pxPerSp
        return heightPx() <= fontSizePx * 2f
    }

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
        // base 16 sp text is far wider than the 88 dp label column, so it
        // must shrink toward the floor and render on a single line.
        val label = cellNode(firstPeriodEnd)
        val labelSizeSp = label.fontSizeSp()
        assertTrue(
            "the date label must shrink below the 16 sp base, was $labelSizeSp",
            labelSizeSp < baseFontSizeSp,
        )
        assertTrue(
            "the date label must respect the $minFontSizeSp sp floor, was $labelSizeSp",
            labelSizeSp >= minFontSizeSp - 0.05f,
        )
        assertTrue(
            "the date label must stay on one line (height ${label.heightPx()})",
            label.isSingleLineAt(labelSizeSp, 2f),
        )
        // The balance value is short enough to keep the base size even at
        // the 2.0 scale: the fit must not shrink what already fits.
        val value = cellNode(firstBalance)
        val valueSizeSp = value.fontSizeSp()
        assertTrue(
            "the short balance value must keep the base size, was $valueSizeSp",
            valueSizeSp >= baseFontSizeSp - 0.05f,
        )
        assertTrue(
            "the balance value must stay on one line (height ${value.heightPx()})",
            value.isSingleLineAt(valueSizeSp, 2f),
        )
    }

    @Test
    fun balanceCellsKeepTheBaseFontAtDefaultScale() {
        // The "no visual change when it already fits" guard: at the default
        // scale every cell keeps its base size (the fit never engages).
        setAppContentAtFontScale(1f)
        openBalanceReport()
        val labelSizeSp = cellNode(firstPeriodEnd).fontSizeSp()
        val valueSizeSp = cellNode(firstBalance).fontSizeSp()
        assertTrue(
            "default-scale date label must stay at the base size, was $labelSizeSp",
            kotlin.math.abs(labelSizeSp - baseFontSizeSp) < 0.05f,
        )
        assertTrue(
            "default-scale balance value must stay at the base size, was $valueSizeSp",
            kotlin.math.abs(valueSizeSp - baseFontSizeSp) < 0.05f,
        )
    }
}
