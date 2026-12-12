package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.ExperimentalTestApi
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assert
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performCustomAccessibilityActionWithLabel
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.unit.dp
import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.R
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.File

/**
 * Issue #75: the "Calendar summary categories" Settings sub-screen and the
 * card it feeds — the Settings entry, all 19 rows in configured order with
 * the top-4 highlight and the divider, the drag-handle reorder, the TalkBack
 * Move up/down actions, immediate persistence, and the card reflection.
 */
class SummaryCategoriesTest : CalendarUiTestBase() {

    override fun captureDirectory(): String = "qa/I75"

    @Before
    override fun setUp() {
        super.setUp()
        // These tests mutate the display-prefs file; reset it so each test
        // starts from the first-launch default order.
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        File(context.filesDir, "useorlose_prefs.json").delete()
    }

    private fun openSummaryCategories() {
        openSettingsFromMenu()
        composeRule.waitForIdle()
        // The entry row sits below the fold on the Settings screen; scroll
        // it into view before capturing so the evidence shows the row.
        composeRule.onNodeWithTag("settings_summary_categories")
            .performScrollTo()
            .assertIsDisplayed()
        capture("settings-entry-row")
        composeRule.onNodeWithTag("settings_summary_categories").performClick()
        composeRule.onNodeWithTag("summary_categories_screen").assertExists()
    }

    /** The top edge (in root px) of one category row. */
    private fun rowTop(key: String): Float =
        composeRule.onNodeWithTag("summary_category_row_$key")
            .fetchSemanticsNode().boundsInRoot.top

    private fun assertRowOrder(keys: List<String>) {
        val tops = keys.map { it to rowTop(it) }
        for (i in 1 until tops.size) {
            assertTrue(
                "${tops[i].first} must sit below ${tops[i - 1].first}: $tops",
                tops[i].second > tops[i - 1].second,
            )
        }
    }

    private fun assertShown(key: String, shown: Boolean) {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val expected = context.getString(
            if (shown) R.string.summary_categories_shown else R.string.summary_categories_not_shown,
        )
        composeRule.onNodeWithTag("summary_category_row_$key").assert(
            SemanticsMatcher.expectValue(
                SemanticsProperties.StateDescription,
                expected,
            ),
        )
    }

    private fun storedOrder(): List<String> {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        return DisplayPrefsStore(context).load().summaryCategories
    }

    @Test
    fun settingsEntryOpensTheSubScreenWithAllNineteenInDefaultOrder() {
        setAppContent()
        waitForBalanceCard()
        openSummaryCategories()
        composeRule.onNodeWithText("Calendar summary categories").assertIsDisplayed()
        composeRule.onNodeWithText(
            "Drag to reorder. The first four show on the Calendar card, left to right.",
        ).assertIsDisplayed()
        // All 19 rows exist in the default configured order, top four first.
        val defaults = CalendarDisplaySettings.DEFAULT_SUMMARY_CATEGORIES
        defaults.forEach { key ->
            composeRule.onNodeWithTag("summary_category_row_$key").assertExists()
        }
        // Rows scrolled beyond the viewport report no bounds, so the order
        // assertion covers the visible prefix; the persisted list covers
        // the full 19 (the sub-screen persists the reconciled order on load).
        assertRowOrder(defaults.take(7))
        assertEquals(defaults, storedOrder())
        assertShown("annual", shown = true)
        assertShown("comp", shown = true)
        assertShown("admin", shown = false)
        assertShown("holiday", shown = false)
        // The muted caption sits right after item 4 (no divider line - the
        // top-4 highlight alone marks the card slots; owner decision).
        composeRule.onNodeWithTag("summary_categories_caption").assertExists()
        composeRule.onNodeWithText(
            "Not shown on the card — these still appear in Balances & date.",
        ).assertExists()
        // Every drag handle announces itself for the screen reader.
        composeRule.onAllNodesWithContentDescription("Reorder").assertCountEquals(19)
        capture("summary-categories-default")
        // Evidence for the full 19-row list: scroll to the last row so the
        // A-Z remainder (rows 5-19, incl. the LWOP spelling) is captured.
        composeRule.onNodeWithTag("summary_category_row_travel_comp")
            .performScrollTo()
            .assertIsDisplayed()
        composeRule.onNodeWithTag("summary_category_row_lwop").assertExists()
        capture("summary-categories-default-bottom")
    }

    @Test
    fun dragMovesAnItemIntoTheTopFourAndPushesTheOldFourthToSlotFive() {
        setAppContent()
        waitForBalanceCard()
        openSummaryCategories()
        capture("summary-categories-before-drag")
        // Court sits at slot 5 in the default order; drag its handle up
        // three slots. A long press, then the move, then the release.
        val pitchPx = with(composeRule.density) { 66.dp.toPx() }
        composeRule.onNodeWithTag("summary_drag_handle_court").performTouchInput {
            down(center)
            advanceEventTime(600)
            moveTo(center - Offset(0f, pitchPx * 3.5f))
            up()
        }
        composeRule.waitForIdle()
        capture("summary-categories-after-drag")
        // The new order: annual, sick, court, credit, comp, admin, ...
        val expected = listOf(
            "annual", "sick", "court", "credit", "comp", "admin", "excused",
            "flex", "fmla", "holiday", "lwop", "military", "other", "overtime",
            "ppl", "religious_comp", "restored_annual", "time_off_award",
            "travel_comp",
        )
        assertRowOrder(expected.take(6))
        assertShown("court", shown = true)
        assertShown("comp", shown = false)
        assertEquals(expected, storedOrder())
        // Back lands on Settings (the previous destination); return to the
        // Calendar tab, where the card shows the new top four left to
        // right: Annual, Sick, Court (0.00 h), Credit.
        composeRule.onNodeWithContentDescription("Back to Calendar").performClick()
        composeRule.onNodeWithTag("tab_calendar").performClick()
        waitForBalanceCard()
        capture("calendar-after-reorder")
        val annual = cardTextBounds("Annual")
        val sick = cardTextBounds("Sick")
        val court = cardTextBounds("Court")
        val credit = cardTextBounds("Credit")
        assertTrue(
            "card slots must read Annual, Sick, Court, Credit left to right",
            annual.left < sick.left && sick.left < court.left && court.left < credit.left,
        )
        composeRule.onNodeWithText("Court").assertIsDisplayed()
        composeRule.onNodeWithText("0.00 h").assertIsDisplayed()
    }

    /**
     * Issue #104: a slow, incremental finger drag (many small moves, like
     * the real long-press gesture) must carry the first disabled row across
     * the caption boundary into the top 4 and persist the new order.
     */
    @Test
    fun slowDragCrossesTheBoundaryIntoTheTopFour() {
        setAppContent()
        waitForBalanceCard()
        openSummaryCategories()
        capture("summary-categories-slow-crossing-before")
        // Admin sits at slot 4, just below the caption. Drag it up two and
        // a half slots in 40 small steps (a real finger crosses the slot
        // midpoints one at a time; the single-event drag in #75 does not).
        val pitchPx = with(composeRule.density) { 66.dp.toPx() }
        composeRule.onNodeWithTag("summary_drag_handle_admin").performTouchInput {
            down(center)
            advanceEventTime(600)
            repeat(40) {
                moveBy(Offset(0f, -pitchPx * 2.5f / 40f))
                advanceEventTime(16)
            }
            up()
        }
        composeRule.waitForIdle()
        capture("summary-categories-slow-crossing-after")
        val expected = listOf(
            "annual", "sick", "admin", "credit", "comp", "court", "excused",
            "flex", "fmla", "holiday", "lwop", "military", "other", "overtime",
            "ppl", "religious_comp", "restored_annual", "time_off_award",
            "travel_comp",
        )
        assertRowOrder(expected.take(6))
        assertShown("admin", shown = true)
        assertShown("comp", shown = false)
        assertEquals(expected, storedOrder())
    }

    /**
     * Issue #104: a disabled row far below the caption replaces an enabled
     * one. Holiday sits at slot 9, below the fold: scroll it into view, then
     * drag it up into the top 4. The finger reaches the top edge before the
     * enabled region, so the edge auto-scroll must carry the row across the
     * caption boundary (the hold lands it in the top 4; the exact slot
     * depends on the hold time, like a real drag).
     */
    @Test
    fun slowDragReplacesAnEnabledCategoryFromFarBelowTheCaption() {
        setAppContent()
        waitForBalanceCard()
        openSummaryCategories()
        val handle = composeRule.onNodeWithTag("summary_drag_handle_holiday")
        handle.performScrollTo().assertIsDisplayed()
        capture("summary-categories-far-drag-before")
        val handleCenterRootY = handle.fetchSemanticsNode().boundsInRoot.center.y
        val holdY = with(composeRule.density) { 60.dp.toPx() }
        handle.performTouchInput {
            down(center)
            advanceEventTime(600)
            val directTravel = handleCenterRootY - holdY
            repeat(60) {
                moveBy(Offset(0f, -directTravel / 60f))
                advanceEventTime(16)
            }
            // Keep the finger jittering inside the auto-scroll band so the
            // list keeps scrolling and the row keeps climbing.
            repeat(200) { i ->
                moveBy(Offset(0f, if (i % 2 == 0) -2f else 2f))
                advanceEventTime(16)
            }
            up()
        }
        composeRule.waitForIdle()
        capture("summary-categories-far-drag-after")
        val stored = storedOrder()
        assertEquals(19, stored.size)
        val slot = stored.indexOf("holiday")
        assertTrue(
            "holiday must land in the top 4, was slot $slot: $stored",
            slot in 0 until 4,
        )
        assertShown("holiday", shown = true)
    }

    /**
     * Issue #104: the real failing flow. The row starts below the fold, so
     * the finger runs out of screen before the top 4: the drag must hold at
     * the top edge while the list auto-scrolls the item up into the enabled
     * region. Asserts the dragged row ends up among the top 4 (the exact
     * slot depends on how long the finger holds, like a real drag).
     */
    @Test
    fun slowDragFromBelowTheFoldIntoTheTopFourUsesEdgeAutoScroll() {
        setAppContent()
        waitForBalanceCard()
        openSummaryCategories()
        // Time-off award sits at slot 17, below the fold.
        val handle = composeRule.onNodeWithTag("summary_drag_handle_time_off_award")
        handle.performScrollTo().assertIsDisplayed()
        capture("summary-categories-fold-drag-before")
        val handleCenterRootY = handle.fetchSemanticsNode().boundsInRoot.center.y
        // Hold the finger in the auto-scroll band (within 72 dp of the top).
        val holdY = with(composeRule.density) { 60.dp.toPx() }
        handle.performTouchInput {
            down(center)
            advanceEventTime(600)
            // Climb until the finger reaches the hold band, in small steps.
            val directTravel = handleCenterRootY - holdY
            repeat(60) {
                moveBy(Offset(0f, -directTravel / 60f))
                advanceEventTime(16)
            }
            // Keep the finger jittering inside the band so pointer moves
            // keep flowing and the auto-scroll carries the row upward.
            repeat(200) { i ->
                moveBy(Offset(0f, if (i % 2 == 0) -2f else 2f))
                advanceEventTime(16)
            }
            up()
        }
        composeRule.waitForIdle()
        capture("summary-categories-fold-drag-after")
        val stored = storedOrder()
        assertEquals(19, stored.size)
        val slot = stored.indexOf("time_off_award")
        assertTrue(
            "time_off_award must land in the top 4, was slot $slot: $stored",
            slot in 0 until 4,
        )
        assertShown("time_off_award", shown = true)
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun talkBackMoveActionsReorderAndPersist() {
        setAppContent()
        waitForBalanceCard()
        openSummaryCategories()
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        composeRule.onNodeWithTag("summary_category_row_holiday")
            .performCustomAccessibilityActionWithLabel(
                context.getString(R.string.summary_categories_move_up),
            )
        composeRule.onNodeWithTag("summary_category_row_comp")
            .performCustomAccessibilityActionWithLabel(
                context.getString(R.string.summary_categories_move_down),
            )
        composeRule.waitForIdle()
        // holiday moved 9 -> 8; comp moved 3 -> 4 (admin took slot 3).
        assertRowOrder(listOf("annual", "sick", "credit", "admin", "comp", "court"))
        assertShown("admin", shown = true)
        assertShown("comp", shown = false)
        assertEquals(
            listOf(
                "annual", "sick", "credit", "admin", "comp", "court",
                "excused", "flex", "holiday", "fmla", "lwop", "military",
                "other", "overtime", "ppl", "religious_comp",
                "restored_annual", "time_off_award", "travel_comp",
            ),
            storedOrder(),
        )
    }

    /** The unmerged Text node bounds for one card label. */
    private fun cardTextBounds(text: String) =
        composeRule.onNodeWithText(text, useUnmergedTree = true)
            .fetchSemanticsNode().boundsInRoot
}
