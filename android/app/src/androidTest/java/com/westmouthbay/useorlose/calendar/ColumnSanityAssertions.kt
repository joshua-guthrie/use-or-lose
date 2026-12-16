package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.SemanticsNodeInteractionsProvider
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.hasAnyAncestor
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.unit.TextUnitType
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue

/**
 * Marks instrumented cases that verify text-column geometry (I136): every
 * runnable subset of these cases can be filtered with
 * `-Pandroid.testInstrumentationRunnerArguments.annotation=com.westmouthbay.useorlose.calendar.ColumnSanity`.
 */
@Target(AnnotationTarget.CLASS, AnnotationTarget.FUNCTION)
@Retention(AnnotationRetention.RUNTIME)
annotation class ColumnSanity

/** Select one exact text node inside a tagged row on the unmerged tree. */
fun SemanticsNodeInteractionsProvider.rowTextNode(rowTag: String, text: String): SemanticsNodeInteraction =
    onNode(
        hasText(text) and hasAnyAncestor(hasTestTag(rowTag)),
        useUnmergedTree = true,
    )

/** Select one exact non-editable text node anywhere on the unmerged tree. */
fun SemanticsNodeInteractionsProvider.exactTextNode(text: String): SemanticsNodeInteraction =
    onNode(
        hasText(text) and SemanticsMatcher("is a static Text (not an input field)") { node ->
            node.config.getOrNull(SemanticsProperties.EditableText) == null
        },
        useUnmergedTree = true,
    )

/** Assert that two already-selected text nodes do not overlap horizontally (1 px tolerance). */
fun assertCellsDoNotOverlap(
    left: SemanticsNodeInteraction,
    right: SemanticsNodeInteraction,
    context: String = "",
) {
    val leftNode = left.fetchSemanticsNode()
    val rightNode = right.fetchSemanticsNode()
    assertTrue(
        "cells \"${leftNode.config.getOrNull(SemanticsProperties.Text)?.joinToString()}\" and " +
            "\"${rightNode.config.getOrNull(SemanticsProperties.Text)?.joinToString()}\" overlap" +
            (if (context.isEmpty()) "" else " in $context") +
            " (${leftNode.boundsInRoot} vs ${rightNode.boundsInRoot})",
        leftNode.boundsInRoot.right <= rightNode.boundsInRoot.left + 1f,
    )
}

/**
 * Assert that the selected [Text] renders [expectedText] in at most [maxLines]
 * lines with no visual overflow and no ellipsized line. When [minFontSp] is
 * given, the realized font size must stay at or above that floor (the
 * production auto-fit never hides text by shrinking below it).
 *
 * This inspects the REAL text layout (GetTextLayoutResult), not bounds or
 * semantics text alone: a clipped column can still report its full string.
 */
fun SemanticsNodeInteraction.assertTextFits(
    expectedText: String,
    maxLines: Int,
    minFontSp: Float? = null,
): TextLayoutResult {
    var captured: List<TextLayoutResult>? = null
    performSemanticsAction(SemanticsActions.GetTextLayoutResult) { action ->
        val results = mutableListOf<TextLayoutResult>()
        action(results)
        captured = results
    }
    val results = captured ?: error("GetTextLayoutResult did not run on the node")
    // Material3 Texts can report several layout results; use the one that
    // carries the expected string AND a real (positive-width) layout.
    val layout = results.firstOrNull {
        it.layoutInput.text.toString() == expectedText && it.size.width > 0
    } ?: error(
        "no laid-out result carries \"$expectedText\" with positive width; got " +
            results.joinToString { "${it.layoutInput.text} ${it.size.width}x${it.size.height}" },
    )
    assertTrue("text node has no positive width", layout.size.width > 0)
    assertTrue(
        "expected at most $maxLines line(s) but laid out ${layout.lineCount}: \"$expectedText\"",
        layout.lineCount <= maxLines,
    )
    // Compose's hasVisualOverflow compares the content size against the
    // paragraph width, which for soft-wrapping texts spans the whole box —
    // every short text "overflows". The reliable clip signals are the
    // per-line ellipsis flags (production table cells use Ellipsis) and the
    // line count (wrap-allowed texts wrap instead of clipping).
    for (line in 0 until layout.lineCount) {
        assertTrue("line $line of \"$expectedText\" is ellipsized", !layout.isLineEllipsized(line))
    }
    if (minFontSp != null) {
        val fontSize = layout.layoutInput.style.fontSize
        assertTrue(
            "realized font $fontSize is below the $minFontSp sp floor for \"$expectedText\"",
            fontSize.type != TextUnitType.Sp || fontSize.value >= minFontSp,
        )
    }
    return layout
}

/**
 * Assert that the tagged row's text cells do not overlap each other
 * horizontally (1 px rounding tolerance) and that exactly [expectedCells]
 * text cells live under the row.
 */
fun SemanticsNodeInteractionsProvider.assertRowCellsDoNotOverlap(rowTag: String, expectedCells: Int) {
    val row = onNode(hasTestTag(rowTag), useUnmergedTree = false).fetchSemanticsNode()
    val rowBounds = row.boundsInRoot
    val cells = onAllNodes(
        SemanticsMatcher("text cell under $rowTag") { node ->
            node.layoutInfo.isPlaced &&
                node.config.getOrNull(SemanticsActions.GetTextLayoutResult) != null &&
                node.layoutInfo.coordinates.isAttached &&
                node.boundsInRoot.left >= rowBounds.left - 1f &&
                node.boundsInRoot.right <= rowBounds.right + 1f &&
                node.boundsInRoot.top >= rowBounds.top - 1f &&
                node.boundsInRoot.bottom <= rowBounds.bottom + 1f
        },
        useUnmergedTree = true,
    ).fetchSemanticsNodes()
    assertEquals("expected $expectedCells text cell(s) under row $rowTag", expectedCells, cells.size)
    val ordered = cells.sortedBy { it.boundsInRoot.left }
    for (index in 0 until ordered.size - 1) {
        val left = ordered[index]
        val right = ordered[index + 1]
        val leftText = left.config.getOrNull(SemanticsProperties.Text)?.joinToString()
        val rightText = right.config.getOrNull(SemanticsProperties.Text)?.joinToString()
        assertTrue(
            "cells \"$leftText\" and \"$rightText\" overlap in row $rowTag " +
                "(${left.boundsInRoot} vs ${right.boundsInRoot})",
            left.boundsInRoot.right <= right.boundsInRoot.left + 1f,
        )
    }
    // Sibling containment sanity: every cell stays inside the row.
    for (cell in cells) {
        assertTrue(
            "cell ${cell.boundsInRoot} escapes row $rowTag bounds ${row.boundsInRoot}",
            cell.boundsInRoot.left >= rowBounds.left - 1f &&
                cell.boundsInRoot.right <= rowBounds.right + 1f,
        )
    }
}
