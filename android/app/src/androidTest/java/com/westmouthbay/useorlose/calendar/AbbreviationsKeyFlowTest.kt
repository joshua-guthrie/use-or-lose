package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.assertTextEquals
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Issue #135: the Abbreviations Key opens from the Calendar hamburger and
 * its table rows are the exact code-derived inventory — the bridge's frozen
 * tile-code table (the same `report_labels` table that writes the tile
 * lines), the card pool and label resources the balance card renders, the
 * four real marker glyphs with their spoken labels, and the "+N" / "h"
 * short forms. The key scrolls to its true end so every marker legend row
 * and both short-form notes are on screen, the final row clears the bottom
 * bar (issue #80-style bounds check), and the end capture proves it. The
 * Calendar tab stays highlighted while the key is open (issue #80
 * parent-highlight behavior).
 */
class AbbreviationsKeyFlowTest : CalendarUiTestBase() {

    override fun captureDirectory(): String = "qa/I135"

    private fun openAbbreviationsKey() {
        dismissAnrDialogs()
        composeRule.onNodeWithTag("calendar_menu_button").performClick()
        // The popup item text is unique while the popup is open (the screen
        // title does not exist yet); text-click is the reliable pattern for
        // dropdown items (see openSettingsFromMenu).
        composeRule.onNodeWithText("Abbreviations Key").performClick()
    }

    private fun waitForKey() {
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithTag("abbreviations_key_title").fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test
    fun keyOpensFromTheMenuAndListsTheCodeDerivedRows() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_menu_button").performClick()
        capture("i135-menu-abbreviations-key")
        openAbbreviationsKey()
        waitForKey()
        composeRule.onNodeWithTag("abbreviations_key_title").assertTextEquals("Abbreviations Key")
        // The tile codes arrive through the bridge; wait for the first cell
        // so the rest of the table is settled before asserting it.
        composeRule.waitUntil(timeoutMillis = 20_000) {
            runCatching {
                composeRule.onNodeWithTag("abbreviations_key_tile_annual").assertTextEquals("A")
            }.isSuccess
        }
        capture("i135-abbreviations-key-top")

        // Every row must equal the code-derived expectation: the bridge's
        // frozen table for the tile column and the BalancePresentation
        // resources for the card and meaning columns.
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val labels = runBlocking { dependencies.bridge.categoryLabels() }
            ?.associate { it.key to it.short } ?: emptyMap()
        CalendarDisplaySettings.DEFAULT_SUMMARY_CATEGORIES.forEach { category ->
            val tile = labels[category]
                ?.takeUnless { BalancePresentation.isHiddenOnCalendarPage(category) }
                ?: "\u2014"
            composeRule.onNodeWithTag("abbreviations_key_tile_$category").assertTextEquals(tile)
            composeRule.onNodeWithTag("abbreviations_key_card_$category")
                .assertTextEquals(BalancePresentation.shortLabel(context, category))
            composeRule.onNodeWithTag("abbreviations_key_meaning_$category")
                .assertTextEquals(BalancePresentation.fullLabel(context, category))
        }
        // Pinned spot checks straight from the issue example.
        composeRule.onNodeWithTag("abbreviations_key_tile_sick").assertTextEquals("S")
        composeRule.onNodeWithTag("abbreviations_key_meaning_annual").assertTextEquals("Annual leave")
        // The Calendar-hidden categories render the em dash in the tile
        // column (issue #61), even though the frozen table carries codes.
        composeRule.onNodeWithTag("abbreviations_key_tile_admin").assertTextEquals("\u2014")
        // Issue #143: holiday is a Calendar-page category again, so its
        // tile carries the frozen code instead of the em dash.
        composeRule.onNodeWithTag("abbreviations_key_tile_holiday").assertTextEquals(labels["holiday"] ?: "H")
        // Marker legend rows carry the same spoken labels the cells announce.
        composeRule.onNodeWithTag("abbreviations_key_marker_HOLIDAY").assertTextEquals("Holiday")
        composeRule.onNodeWithTag("abbreviations_key_marker_PAYDAY").assertTextEquals("Payday")
        composeRule.onNodeWithTag("abbreviations_key_marker_PERIOD_END").assertTextEquals("Pay-period end")
        composeRule.onNodeWithTag("abbreviations_key_marker_YEAR_END").assertTextEquals("Leave-year end")
        // The other short forms: the "+N" tile overflow line and the "h"
        // hours abbreviation of the full-width day list.
        composeRule.onNodeWithTag("abbreviations_key_short_code_+N").assertTextEquals("+N")
        composeRule.onNodeWithTag("abbreviations_key_short_meaning_+N")
            .assertTextEquals("More entries on this day")
        composeRule.onNodeWithTag("abbreviations_key_short_code_h").assertTextEquals("h")
        composeRule.onNodeWithTag("abbreviations_key_short_meaning_h").assertTextEquals("Hours")

        // Scroll to the TRUE end of the key: the "h" hours note is the last
        // row, so scrolling it into view lands the container at its maximum
        // scroll position (the earlier mid-scroll capture only showed the
        // Holiday marker row at the bottom edge — image-agent feedback).
        composeRule.onNodeWithTag("abbreviations_key_short_meaning_h").performScrollTo()
        composeRule.waitForIdle()
        // Every marker legend row renders its meaning text at the end
        // position, and both short-form notes are on screen.
        composeRule.onNodeWithTag("abbreviations_key_marker_HOLIDAY").assertIsDisplayed()
        composeRule.onNodeWithTag("abbreviations_key_marker_PAYDAY").assertIsDisplayed()
        composeRule.onNodeWithTag("abbreviations_key_marker_PERIOD_END").assertIsDisplayed()
        composeRule.onNodeWithTag("abbreviations_key_marker_YEAR_END").assertIsDisplayed()
        composeRule.onNodeWithTag("abbreviations_key_short_code_+N").assertIsDisplayed()
        composeRule.onNodeWithTag("abbreviations_key_short_meaning_+N").assertIsDisplayed()
        composeRule.onNodeWithTag("abbreviations_key_short_code_h").assertIsDisplayed()
        val lastRow = composeRule.onNodeWithTag("abbreviations_key_short_meaning_h")
            .assertIsDisplayed()
            .fetchSemanticsNode()
            .boundsInRoot
        // Issue #80-style bounds check: the final note row must sit entirely
        // above the bottom bar's top edge, never underneath it (1 px
        // tolerance, matching the navigation-sweep convention).
        val barTop = composeRule.onNodeWithTag("bottom_bar").fetchSemanticsNode().boundsInRoot.top
        assertTrue(
            "The last key row (bottom ${lastRow.bottom}px) must clear the bottom bar " +
                "(top ${barTop}px)",
            lastRow.bottom <= barTop + 1f,
        )
        capture("i135-abbreviations-key-end")
    }

    @ColumnSanity
    @Test
    fun abbreviationColumnsFitTheirLongestLabels() {
        setAppContent()
        waitForBalanceCard()
        openAbbreviationsKey()
        waitForKey()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            runCatching {
                composeRule.onNodeWithTag("abbreviations_key_tile_annual").assertTextEquals("A")
            }.isSuccess
        }
        // The tile codes stay on one line; the card and meaning columns keep
        // their longest labels intact.
        composeRule.onNodeWithTag("abbreviations_key_tile_annual")
            .assertTextFits("A", maxLines = 1)
        composeRule.onNodeWithTag("abbreviations_key_card_admin")
            .assertTextFits("Admin", maxLines = 1)
        composeRule.onNodeWithTag("abbreviations_key_meaning_admin").performScrollTo()
            .assertTextFits("Administrative leave", maxLines = 2)
        composeRule.onNodeWithTag("abbreviations_key_meaning_ppl").performScrollTo()
            .assertTextFits("Paid parental leave", maxLines = 2)
        composeRule.onNodeWithTag("abbreviations_key_marker_PERIOD_END")
            .assertTextFits("Pay-period end", maxLines = 1)
        composeRule.onNodeWithTag("abbreviations_key_short_meaning_+N")
            .assertTextFits("More entries on this day", maxLines = 2)
    }

    @Test
    fun keyKeepsTheCalendarTabHighlightedAndBackReturnsToTheCalendar() {
        setAppContent()
        waitForBalanceCard()
        openAbbreviationsKey()
        waitForKey()
        // Issue #80 parent-highlight behavior: the Calendar tab stays
        // selected while the key screen is open.
        composeRule.onNodeWithTag("tab_calendar").assertIsSelected()
        composeRule.onNodeWithTag("abbreviations_key_back").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithTag("calendar_top_bar_title").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("calendar_top_bar_title").assertIsDisplayed()
    }
}
