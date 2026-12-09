package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.width
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.assertIsDisplayed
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
import androidx.compose.ui.unit.dp
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.Until
import com.westmouthbay.useorlose.ui.UseOrLoseApp
import com.westmouthbay.useorlose.ui.theme.UseOrLoseTheme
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
        // Day tiles round to one decimal place (issue #35); every other
        // surface keeps two decimals.
        composeRule.onNodeWithText("A \u22128.0").assertIsDisplayed()
        composeRule.onNodeWithText("A \u22122.0").assertIsDisplayed()
        composeRule.onNodeWithText("A \u22124.0").assertIsDisplayed()
        composeRule.onNodeWithText("A +6.0").assertIsDisplayed()
        composeRule.onNodeWithText("S +4.0").assertIsDisplayed()
        composeRule.onNodeWithText("A \u22123.0").assertIsDisplayed()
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
        dismissAnrDialogs()
        tapScreenAt(540f, 907f)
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
    fun bottomTabsOpenPlaceholdersAndReturnToCalendar() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Monthly usage").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Monthly usage").assertIsDisplayed()
        composeRule.onNodeWithTag("tab_settings").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Leave-year maintenance").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Leave-year maintenance").assertIsDisplayed()
        composeRule.onNodeWithTag("tab_calendar").performClick()
        composeRule.onNodeWithText("As of today \u00b7 Jan 16, 2026").assertIsDisplayed()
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
        // The share cache holds the generated attachment for the displayed month.
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val artifact = java.io.File(context.cacheDir, "share/use-or-lose-2026-01.pdf")
        assert(artifact.exists() && artifact.length() > 0L) { "The January PDF was not rendered." }
        device.pressBack()
    }
}
