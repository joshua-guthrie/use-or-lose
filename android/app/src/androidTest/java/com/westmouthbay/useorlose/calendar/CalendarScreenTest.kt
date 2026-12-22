package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.width
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotSelected
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.assertTextEquals
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.unit.dp
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.Until
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import com.westmouthbay.useorlose.ui.UseOrLoseApp
import com.westmouthbay.useorlose.ui.theme.UseOrLoseTheme
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The Calendar main screen against the pinned fixture and frozen clock:
 * balance card, month row, grid markers and activity, the full-width day
 * list fallback, Menu > Today and the month picker.
 */
class CalendarScreenTest : CalendarUiTestBase() {

    @Test
    fun cardShowsTodayHeaderAndFixtureBalances() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_screen").assertIsDisplayed()
        composeRule.onNodeWithText("As of today \u00b7 Jan 16, 2026").assertIsDisplayed()
        composeRule.onNodeWithText("Annual").assertIsDisplayed()
        composeRule.onNodeWithText("90.00 h").assertIsDisplayed()
        composeRule.onNodeWithText("Sick").assertIsDisplayed()
        composeRule.onNodeWithText("20.00 h").assertIsDisplayed()
    }

    /** A05: the four-slot balance card keeps equal cell widths and full text. */
    @ColumnSanity
    @Test
    fun balanceCardSlotsFitWithoutOverlapAtEqualWidths() {
        setAppContent()
        waitForBalanceCard()
        val labels = listOf("Annual", "Sick", "Credit", "Comp")
        for (label in labels) {
            composeRule.exactTextNode(label).assertTextFits(label, maxLines = 1)
        }
        composeRule.exactTextNode("90.00 h").assertTextFits("90.00 h", maxLines = 1)
        composeRule.exactTextNode("20.00 h").assertTextFits("20.00 h", maxLines = 1)
        // Equal cell widths: the four slot labels start at equal left deltas
        // (1 px rounding tolerance).
        val lefts = labels.map { composeRule.exactTextNode(it).fetchSemanticsNode().boundsInRoot.left }
        val deltas = lefts.zipWithNext { first, second -> second - first }
        assertTrue("slot left deltas drifted: $deltas", deltas.all { kotlin.math.abs(it - deltas.first()) <= 1f })
        // No two adjacent slots overlap: each slot's value ends before the
        // next slot's label starts.
        assertCellsDoNotOverlap(
            composeRule.exactTextNode("90.00 h"),
            composeRule.exactTextNode("Sick"),
            "balance card slots",
        )
        assertCellsDoNotOverlap(
            composeRule.exactTextNode("20.00 h"),
            composeRule.exactTextNode("Credit"),
            "balance card slots",
        )
    }

    @Test
    fun topBarShowsCalendarTitleWithoutDuplicateHeading() {
        // Issue #72: the top bar reads "Calendar" (the screen-title pattern
        // the other top bars use) and the redundant "Calendar" heading row
        // below it is gone. The bottom nav tab is also labeled "Calendar",
        // so the title is pinned by its tag and the heading removal by the
        // two-node count plus the title sitting directly above the card.
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_top_bar_title")
            .assertIsDisplayed()
            .assertTextEquals("Calendar")
        val titleBounds = composeRule.onNodeWithTag("calendar_top_bar_title")
            .fetchSemanticsNode().boundsInRoot
        val cardBounds = composeRule.onNodeWithTag("calendar_balance_card")
            .fetchSemanticsNode().boundsInRoot
        assertTrue(titleBounds.bottom <= cardBounds.top)
        assertEquals(
            2,
            composeRule.onAllNodesWithText("Calendar").fetchSemanticsNodes().size,
        )
    }

    @Test
    fun holidayEntryAppearsOnTheCalendarGrid() {
        // Issue #143: seed one holiday entry on January 21 (an otherwise
        // empty day) before the app content loads, so the cached month view
        // carries it.
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        runBlocking {
            val snapshot = (coordinator.open() as OpenResult.Ready).snapshot
            val ledger = JSONObject(snapshot.files.getValue("leave_years/2026.json"))
            ledger.getJSONArray("transactions").put(
                JSONObject()
                    .put("id", "20260121-holiday-seed").put("date", "2026-01-21").put("category", "holiday")
                    .put("direction", "used").put("hours", 8.0).put("description", "")
                    .put("status", "approved").put("source", "manual").put("void", false),
            )
            val candidate = StoreCandidate(snapshot.files)
                .put("leave_years/2026.json", ledger.toString())
            val published = coordinator.publish(candidate, snapshot.generationId, "holiday-grid-seed")
            assertTrue("seeding the holiday entry failed: $published", published is PublishResult.Published)
        }
        setAppContent()
        waitForBalanceCard()
        // The tile's merged semantics carry the core display line
        // (formatDayTileLine trims "H -8.00" to "H −8" with the typographic
        // minus) and the spoken text; read them from the cell so a
        // partially clipped grid row cannot produce a false "not
        // displayed".
        runCatching { composeRule.onNodeWithTag("calendar_day_2026-01-21").performScrollTo() }
        val cell = composeRule.onNodeWithTag("calendar_day_2026-01-21").fetchSemanticsNode()
        val texts = cell.config.getOrNull(SemanticsProperties.Text).orEmpty().map { it.text }
        assertTrue("the holiday tile line is missing, got $texts", texts.contains("H \u22128"))
        val description = cell.config.getOrNull(SemanticsProperties.ContentDescription)
            ?.joinToString() ?: ""
        assertTrue(
            "the holiday entry is not spoken, got '$description'",
            description.contains("8.00 hours holiday used"),
        )
    }

    @Test
    fun monthRowShowsJanuary2026() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithText("January 2026").assertIsDisplayed()
    }

    @Test
    fun gridShowsMarkersAndActivityLines() {
        setAppContent()
        waitForBalanceCard()
        // Day tiles trim insignificant zeros (issue #35) but never round
        // to tenths (D4, #183); every other surface keeps two decimals.
        composeRule.onNodeWithText("A \u22128").assertIsDisplayed()
        composeRule.onNodeWithText("A \u22122").assertIsDisplayed()
        composeRule.onNodeWithText("A \u22124").assertIsDisplayed()
        composeRule.onNodeWithText("A +6").assertIsDisplayed()
        composeRule.onNodeWithText("S +4").assertIsDisplayed()
        composeRule.onNodeWithText("A \u22123").assertIsDisplayed()
        composeRule
            .onNodeWithContentDescription("Thursday, January 1, 2026. Holiday, New Year's Day")
            .assertIsDisplayed()
        composeRule
            .onNodeWithContentDescription("Monday, January 19, 2026. Holiday, Martin Luther King Jr. Day")
            .assertIsDisplayed()
        composeRule
            .onNodeWithContentDescription("Saturday, January 24, 2026. Pay-period end, Period 1. 6.00 hours annual leave earned. 4.00 hours sick leave earned")
            .assertIsDisplayed()
        composeRule
            .onNodeWithContentDescription("Friday, January 30, 2026. Payday")
            .assertIsDisplayed()
        composeRule
            .onNodeWithContentDescription("Friday, January 16, 2026. 2.00 hours annual leave used")
            .assertIsDisplayed()
    }

    @Test
    fun tappingADayOpensTheReadOnlyDayRouteAndBackPreservesCutoff() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_day_2026-01-16").performClick()
        composeRule.onNodeWithText("Edit day").assertIsDisplayed()
        composeRule.onNodeWithText("Friday, Jan 16, 2026").assertIsDisplayed()
        composeRule.onNodeWithText("Leave activity").assertIsDisplayed()
        composeRule.onNodeWithText("Annual leave").assertIsDisplayed()
        composeRule.onNodeWithText("2.00 h used").assertIsDisplayed()
        // A day with saved leave offers the renamed edit control.
        composeRule.onNodeWithText("Edit Leave").assertIsDisplayed()
        composeRule.onNodeWithContentDescription("Back to Calendar").performClick()
        composeRule.onNodeWithText("As of today \u00b7 Jan 16, 2026").assertIsDisplayed()
        composeRule.onNodeWithText("90.00 h").assertIsDisplayed()
    }

    @Test
    fun dayRouteShowsTheStoredCommentUnderEachLeaveInstance() {
        // Issue #100: each instance lists the comment the user entered,
        // in a smaller font, under the leave row.
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_day_2026-01-24").performClick()
        composeRule.onNodeWithText("Edit day").assertIsDisplayed()
        composeRule.onNodeWithText("Leave activity").assertIsDisplayed()
        composeRule
            .onNodeWithText("Comment: Automatic annual leave accrual for pay period 1")
            .performScrollTo()
            .assertIsDisplayed()
        composeRule
            .onNodeWithText("Comment: Automatic sick leave accrual for pay period 1")
            .performScrollTo()
            .assertIsDisplayed()
        capture("I100-day-screen-accrual-comments")
    }

    @Test
    fun emptyDayShowsNoEntries() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_day_2026-01-21").performClick()
        composeRule.onNodeWithText("Edit day").assertIsDisplayed()
        composeRule.onNodeWithText("Wednesday, Jan 21, 2026").assertIsDisplayed()
        composeRule.onNodeWithText("No entries").assertIsDisplayed()
        // A day with no saved leave has nothing to edit: the edit control is
        // hidden and only Add Leave is offered (issues #11/#12).
        assertTrue(composeRule.onAllNodesWithTag("day_edit_entry").fetchSemanticsNodes().isEmpty())
        composeRule.onNodeWithTag("day_add_entry").assertIsDisplayed()
    }

    @Test
    fun monthPickerSelectsAMonthAndPreservesTheCutoff() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_month_selector").performClick()
        composeRule.onNodeWithText("Choose month").assertIsDisplayed()
        composeRule.onNodeWithText("February").performClick()
        composeRule.onNodeWithText("February 2026").assertIsDisplayed()
        composeRule.onNodeWithText("90.00 h").assertIsDisplayed()
    }

    @Test
    fun dayCellsShareOneUniformHeightAcrossTheGrid() {
        // Issue #34: every day tile has the same height whether the day is
        // empty, carries one entry, or carries several. August 2026 is a
        // six-row month, so the grid covers empty and populated rows in one
        // layout pass. On this device the six rows exceed the grid area, so
        // the layout takes the scroll branch - the branch that used to let
        // each row size itself to its content. The fill branch is uniform
        // by construction (equal weights plus fillMaxHeight).
        setAppContent()
        waitForBalanceCard()
        navigateToAugust()
        assertUniformDayCellHeights()
    }

    @Test
    fun dayWithThreeEntriesShowsAllThreeTileLinesWithoutOverflowOrClipping() {
        // Issue #56: January 24 already carries the two pay-period accruals;
        // seed a third manual row as a test-only store generation so the
        // pinned fixture files stay untouched.
        seedExtraTransaction(
            date = "2026-01-24",
            id = "20260124-090",
            category = "annual",
            direction = "used",
            hours = 1.25,
        )
        setAppContent()
        waitForBalanceCard()
        assertTileLineDisplayed("A +6")
        assertTileLineDisplayed("S +4")
        assertTileLineDisplayed("A \u22121.25")
        // Exactly three entries: the overflow line stays hidden.
        assertTrue(composeRule.onAllNodesWithText("+1").fetchSemanticsNodes().isEmpty())
        // The third line sits fully inside its day cell (no clipping). The
        // cell merges its descendants, so the line bounds come from the
        // unmerged tree while the cell bounds come from the merged node.
        val cell = composeRule.onNodeWithTag("calendar_day_2026-01-24")
            .fetchSemanticsNode().boundsInRoot
        val line = composeRule.onNodeWithText("A \u22121.25", useUnmergedTree = true)
            .fetchSemanticsNode().boundsInRoot
        assertTrue("third line clips below its cell: $line vs $cell", line.bottom <= cell.bottom)
        // Tapping still opens the day route with every entry.
        composeRule.onNodeWithTag("calendar_day_2026-01-24").performClick()
        composeRule.onNodeWithText("Edit day").assertIsDisplayed()
        composeRule.onNodeWithText("6.00 h earned").assertIsDisplayed()
        composeRule.onNodeWithText("4.00 h earned").assertIsDisplayed()
        composeRule.onNodeWithText("1.25 h used").assertIsDisplayed()
    }

    @Test
    fun dayWithFourEntriesKeepsTheOverflowCountAndTheDayRoute() {
        seedExtraTransaction("2026-01-24", "20260124-090", "annual", "used", 1.25)
        seedExtraTransaction("2026-01-24", "20260124-091", "annual", "used", 0.5)
        setAppContent()
        waitForBalanceCard()
        // Three lines plus "+1" for the fourth entry; the fourth line
        // itself stays hidden on the tile.
        assertTileLineDisplayed("A +6")
        assertTileLineDisplayed("S +4")
        assertTileLineDisplayed("A \u22121.25")
        assertTileLineDisplayed("+1")
        // The overflow line fits inside its cell (unmerged bounds, as the
        // cell merges its descendants), and keeps the issue #56 polish
        // bottom clearance below it instead of sitting flush on the edge.
        val cell = composeRule.onNodeWithTag("calendar_day_2026-01-24")
            .fetchSemanticsNode().boundsInRoot
        val overflow = composeRule.onNodeWithText("+1", useUnmergedTree = true)
            .fetchSemanticsNode().boundsInRoot
        assertTrue("overflow line clips below its cell: $overflow vs $cell", overflow.bottom <= cell.bottom)
        val clearancePx = cell.bottom - overflow.bottom
        val minClearancePx = with(composeRule.density) { 4.dp.toPx() }
        assertTrue(
            "overflow line lacks bottom clearance: $overflow vs $cell ($clearancePx px)",
            clearancePx >= minClearancePx - 0.5f,
        )
        // The day route still reveals every entry, including the hidden one.
        composeRule.onNodeWithTag("calendar_day_2026-01-24").performClick()
        composeRule.onNodeWithText("Edit day").assertIsDisplayed()
        composeRule.onNodeWithText("1.25 h used").assertIsDisplayed()
        composeRule.onNodeWithText("0.50 h used").assertIsDisplayed()
    }

    @Test
    fun holidayShowsOnTheCalendarGridWhileAdminStaysHidden() {
        // Issue #143: holiday leave appears on the Calendar page grid like
        // any other entry; admin leave stays hidden (issue #61). Seed one
        // of each on two otherwise-empty fixture days.
        seedExtraTransaction("2026-01-09", "20260109-090", "holiday", "used", 8.0)
        seedExtraTransaction("2026-01-10", "20260110-090", "admin", "used", 2.0)
        setAppContent()
        waitForBalanceCard()
        // The grid renders (the fixture annual line proves it)...
        assertTileLineDisplayed("A \u22128")
        // Evidence for the issue #143 visual review: the calendar page with
        // the two seeded categories.
        capture("issue143-01-calendar-grid")
        // ...the holiday line shows, the admin line does not.
        assertTileLineDisplayed("H \u22128")
        assertTrue(
            composeRule.onAllNodesWithText("Admin \u22122", useUnmergedTree = true)
                .fetchSemanticsNodes().isEmpty(),
        )
        // The balance card keeps the tracked categories (its future shape
        // belongs to issue #75); the day route still shows every entry.
        composeRule.onNodeWithText("Annual").assertIsDisplayed()
        composeRule.onNodeWithText("90.00 h").assertIsDisplayed()
        // The day route still shows every entry, holiday and admin included:
        // nothing is deleted, the page just does not summarize admin.
        composeRule.onNodeWithTag("calendar_day_2026-01-09").performClick()
        composeRule.onNodeWithText("Edit day").assertIsDisplayed()
        composeRule.onNodeWithText("Holiday").assertIsDisplayed()
        composeRule.onNodeWithText("8.00 h used").assertIsDisplayed()
        capture("issue143-02-day-route-holiday")
        composeRule.onNodeWithContentDescription("Back to Calendar").performClick()
        composeRule.onNodeWithTag("calendar_day_2026-01-10").performClick()
        composeRule.onNodeWithText("Administrative leave").assertIsDisplayed()
        composeRule.onNodeWithText("2.00 h used").assertIsDisplayed()
        capture("issue143-03-day-route-admin")
        composeRule.onNodeWithContentDescription("Back to Calendar").performClick()
        // The full list shows the holiday day's entry and still reads the
        // admin day as empty. The RAM-constrained emulator intermittently
        // overlays ANR dialogs that swallow taps: dismiss one first, then
        // toggle. The list rows compose lazily, so wait on the first row
        // (January 1) and scroll to the seeded days.
        dismissAnrDialogs()
        composeRule.onNodeWithTag("calendar_full_list_toggle").performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Thursday, January 1").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule
            .onNodeWithTag("calendar_day_list")
            .performScrollToNode(hasTestTag("calendar_day_2026-01-09"))
        capture("issue143-04-full-list")
        assertDayListRowMentionsHoliday("calendar_day_2026-01-09")
        composeRule
            .onNodeWithTag("calendar_day_list")
            .performScrollToNode(hasTestTag("calendar_day_2026-01-10"))
        assertDayListRowShowsNoAdmin("calendar_day_2026-01-10")
    }

    /**
     * The merged day-list row for [tag] names the seeded holiday entry
     * (issue #143).
     */
    private fun assertDayListRowMentionsHoliday(tag: String) {
        val node = composeRule.onNodeWithTag(tag).fetchSemanticsNode()
        val texts = node.config.getOrNull(SemanticsProperties.Text).orEmpty()
            .map { it.text }
        assertTrue("$tag should mention the holiday entry, got $texts", texts.any { it.contains("Holiday") })
    }

    /**
     * The merged day-list row for [tag] carries its body text ("No
     * entries") and must not mention admin (issue #61).
     */
    private fun assertDayListRowShowsNoAdmin(tag: String) {
        val node = composeRule.onNodeWithTag(tag).fetchSemanticsNode()
        val texts = node.config.getOrNull(SemanticsProperties.Text).orEmpty()
            .map { it.text }
        assertTrue("$tag should read as an empty day, got $texts", texts.contains("No entries"))
        assertTrue(
            "$tag must not mention admin, got $texts",
            texts.none { it.contains("Admin") },
        )
    }

    private fun navigateToAugust() {
        composeRule.onNodeWithTag("calendar_month_selector").performClick()
        composeRule.onNodeWithText("August").performScrollTo().performClick()
        composeRule.onNodeWithText("August 2026").assertIsDisplayed()
    }

    private fun assertUniformDayCellHeights() {
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("calendar_day_2026-08-01").fetchSemanticsNodes().isNotEmpty()
        }
        val dayCellMatcher = SemanticsMatcher("has test tag starting with calendar_day_") { node ->
            node.config.getOrNull(SemanticsProperties.TestTag)?.startsWith("calendar_day_") == true
        }
        val nodes = composeRule.onAllNodes(dayCellMatcher).fetchSemanticsNodes()
        assertTrue("no day cells found", nodes.isNotEmpty())
        val heights = nodes.map { it.boundsInRoot.height }
        val uniform = heights.max()
        // Trailing rows may straddle the scroll fold; their cells report a
        // clipped (shorter or zero) height. Issue #56 raised the row height
        // from 72 dp to 88 dp, so up to two rows can now sit at the fold:
        // allow two rows' worth of cells below the uniform height. Every
        // other cell must be exactly uniform, and no cell may be taller -
        // the bug this pins is rows growing with their content (issue #34).
        assertTrue(
            "most cells must share the uniform height, got $heights",
            heights.count { it == uniform } >= heights.size - 14,
        )
        assertTrue(
            "no cell may exceed the uniform height, got $heights",
            heights.all { it <= uniform },
        )
    }

    @Test
    fun monthPickerListScrollsToDecemberWithTheCancelPinned() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_month_selector").performClick()
        // The twelve months scroll under the pinned Cancel pill.
        composeRule.onNodeWithText("December").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithText("Cancel").assertIsDisplayed()
    }

    @Test
    fun menuDismissalPreservesStateAndTodayResets() {
        setAppContent()
        waitForBalanceCard()
        // Browse to February first.
        composeRule.onNodeWithTag("calendar_month_selector").performClick()
        composeRule.onNodeWithText("February").performClick()
        composeRule.onNodeWithText("February 2026").assertIsDisplayed()

        // Open the menu; only Today is delivered in I05.
        composeRule.onNodeWithTag("calendar_menu_button").performClick()
        composeRule.onNodeWithText("Today").assertIsDisplayed()

        // Dismiss with a real outside tap on the non-interactive weekday
        // header area: month and cutoff are preserved. The RAM-constrained
        // emulator may show ANR dialogs that swallow input; clear them first.
        // Issue #135: the dropdown grew by the Abbreviations Key item, so
        // the tap point moved below the taller dropdown (the old y=907
        // landed on the last menu item and opened the key screen). The
        // popup still swallows the outside touch, so it only dismisses.
        dismissAnrDialogs()
        tapScreenAt(540f, 1095f)
        composeRule.waitUntil(timeoutMillis = 10_000) {
            composeRule.onAllNodesWithText("Today").fetchSemanticsNodes().isEmpty()
        }
        composeRule.onNodeWithText("February 2026").assertIsDisplayed()
        composeRule.onNodeWithText("90.00 h").assertIsDisplayed()

        // Dismiss with system Back as well, then use Today.
        composeRule.onNodeWithTag("calendar_menu_button").performClick()
        composeRule.onNodeWithText("Today").assertIsDisplayed()
        dismissAnrDialogs()
        pressBack()
        composeRule.waitUntil(timeoutMillis = 5_000) {
            composeRule.onAllNodesWithText("Today").fetchSemanticsNodes().isEmpty()
        }
        composeRule.onNodeWithText("February 2026").assertIsDisplayed()

        // Today resets the month and the cutoff.
        composeRule.onNodeWithTag("calendar_menu_button").performClick()
        composeRule.onNodeWithText("Today").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("January 2026").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("90.00 h").assertIsDisplayed()
    }

    @Test
    fun reportsTabAndHamburgerSettingsReturnToCalendar() {
        setAppContent()
        waitForBalanceCard()
        // Issue #80: the bottom Settings tab is gone.
        composeRule.onNodeWithTag("tab_settings").assertDoesNotExist()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Month report").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Month report").assertIsDisplayed()
        // Issue #80: Settings moved from the bottom bar into the Calendar
        // hamburger. There is no Settings tab anywhere anymore.
        composeRule.onNodeWithTag("tab_calendar").performClick()
        composeRule.onNodeWithText("As of today \u00b7 Jan 16, 2026").assertIsDisplayed()
        openSettingsFromMenu()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Leave-year maintenance").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Leave-year maintenance").assertIsDisplayed()
        composeRule.onNodeWithTag("tab_calendar").performClick()
        composeRule.onNodeWithText("As of today \u00b7 Jan 16, 2026").assertIsDisplayed()
    }

    @Test
    fun hamburgerSettingsBackArrowReturnsToCalendar() {
        setAppContent()
        waitForBalanceCard()
        openSettingsFromMenu()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Leave-year maintenance").fetchSemanticsNodes().isNotEmpty()
        }
        // Issue #80 follow-up: the Settings screen keeps its parent tab
        // highlighted — the Calendar tab is selected, Reports is not, so
        // the bar never shows no selection.
        composeRule.onNodeWithTag("tab_calendar").assertIsSelected()
        composeRule.onNodeWithTag("tab_reports").assertIsNotSelected()
        // The Settings top-bar arrow (dead since the I05-02 placeholder)
        // now returns to the Calendar because Settings is pushed from the
        // hamburger.
        composeRule.onNodeWithTag("settings_back").performClick()
        composeRule.onNodeWithText("As of today \u00b7 Jan 16, 2026").assertIsDisplayed()
        composeRule.onNodeWithTag("tab_calendar").assertIsSelected()
    }

    @Test
    fun fullListToggleSwitchesBetweenGridAndList() {
        setAppContent()
        waitForBalanceCard()
        // The grid is the default.
        composeRule.onNodeWithText("Sun").assertIsDisplayed()
        composeRule.onNodeWithTag("calendar_full_list_toggle").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Thursday, January 1").fetchSemanticsNodes().isNotEmpty()
        }
        // The day list is on; the toggle now offers the grid.
        composeRule.onNodeWithTag("calendar_full_list_toggle").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Sun").fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test
    fun narrowWidthFallsBackToTheDayList() {
        composeRule.setContent {
            UseOrLoseTheme {
                Box(Modifier.width(300.dp)) {
                    UseOrLoseApp(dependencies)
                }
            }
        }
        waitForBalanceCard()
        composeRule.onNodeWithText("Thursday, January 1").assertIsDisplayed()
        // Each row spells out its schedule events: January 1 carries the
        // holiday, January 21 has no entries.
        composeRule.onNodeWithText("Holiday, New Year's Day").assertIsDisplayed()
        composeRule.onAllNodesWithText("No entries").onFirst().assertIsDisplayed()
        composeRule
            .onNodeWithTag("calendar_day_list")
            .performScrollToNode(hasTestTag("calendar_day_2026-01-24"))
        composeRule
            .onNodeWithText("Pay-period end, Period 1", substring = true)
            .assertIsDisplayed()
        composeRule
            .onNodeWithTag("calendar_day_list")
            .performScrollToNode(hasTestTag("calendar_day_2026-01-22"))
        composeRule.onNodeWithTag("calendar_day_2026-01-22").performClick()
        composeRule.onNodeWithText("Edit day").assertIsDisplayed()
        composeRule.onNodeWithText("Thursday, Jan 22, 2026").assertIsDisplayed()
        composeRule.onNodeWithText("Annual leave").assertIsDisplayed()
        composeRule.onNodeWithText("4.00 h used").assertIsDisplayed()
    }

    @Test
    fun calendarShareOpensTheSharesheetWithTheRenderedMonthPdf() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_share").performClick()
        val device = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())
        val chooser = device.wait(Until.hasObject(By.text("Share the report")), 15_000)
        assert(chooser != null) { "The Sharesheet did not open." }
        // Issue #16: the attachment is the shared renderer's Calendar PDF,
        // written through the report-share cache (the pre-Row-8 phone table
        // path is retired).
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val directory = java.io.File(context.cacheDir, "report-share")
        val pdfs = directory.listFiles()?.filter { it.name.endsWith(".pdf") } ?: emptyList()
        assert(pdfs.isNotEmpty()) { "The January PDF was not rendered." }
        device.pressBack()
    }
}
