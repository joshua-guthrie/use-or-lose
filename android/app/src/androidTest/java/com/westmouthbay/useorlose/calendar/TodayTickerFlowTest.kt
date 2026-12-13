package com.westmouthbay.useorlose.calendar

import android.content.Context
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.lifecycle.Lifecycle
import com.chaquo.python.Python
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreBridge
import com.westmouthbay.useorlose.core.TimeSource
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import com.westmouthbay.useorlose.ui.UseOrLoseApp
import com.westmouthbay.useorlose.ui.theme.UseOrLoseTheme
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate

/**
 * Issue #126 Part A acceptance on the device: the TodayTicker keeps the
 * captured "today" fresh while the app is open. The store and Python are
 * the real fixture ones; only the clock is a controllable seam, and the
 * foreground tests shorten the tick interval so the hourly loop path runs
 * without waiting an hour.
 */
class TodayTickerFlowTest : CalendarUiTestBase() {

    /** The controllable clock; read by the ticker on the main thread. */
    @Volatile
    private var clockDate: String = CalendarDeveloperConfig.FIXTURE_LOCAL_DATE

    override fun createDependencies(context: Context): AppDependencies =
        AppDependencies(
            bridge = CoreBridge(Python.getInstance()),
            store = StoreCoordinator(StorePaths.forContext(context)),
            timeSource = TimeSource { LocalDate.parse(clockDate) },
            displaySettings = displaySettings(),
            appContext = context,
            displayPrefs = com.westmouthbay.useorlose.calendar.DisplayPrefsStore(context),
        )

    override fun captureDirectory(): String = "qa/I126A"

    /** The app content with a short tick so foreground tests run in seconds. */
    private fun setAppContentWithShortTick() {
        dismissAnrDialogs()
        composeRule.setContent {
            UseOrLoseTheme {
                UseOrLoseApp(dependencies, tickIntervalMillis = 500L)
            }
        }
    }

    /** Wait until a text node exists and is displayed. */
    private fun waitForDisplayedText(text: String) {
        composeRule.waitUntil(30_000) {
            dismissAnrDialogs()
            runCatching {
                composeRule.onNodeWithText(text).assertIsDisplayed()
            }.isSuccess
        }
        composeRule.onNodeWithText(text).assertIsDisplayed()
    }

    private fun assertNoText(text: String) {
        assertTrue(
            "Unexpected text on screen: $text",
            composeRule.onAllNodesWithText(text).fetchSemanticsNodes().isEmpty(),
        )
    }

    @Test
    fun foregroundMidnightTickMovesAsOfTodayAndKeepsTheGrid() {
        setAppContentWithShortTick()
        waitForBalanceCard()
        waitForDisplayedText("As of today \u00b7 Jan 16, 2026")
        composeRule.onNodeWithText("January 2026").assertIsDisplayed()

        // Cross Jan 16 -> 17 while the app sits open on the Calendar.
        clockDate = "2026-01-17"
        waitForDisplayedText("As of today \u00b7 Jan 17, 2026")

        // No reload: the month stays, the balances stay, the grid stays.
        composeRule.onNodeWithText("January 2026").assertIsDisplayed()
        composeRule.onNodeWithText("90.00 h").assertIsDisplayed()
        composeRule.onNodeWithText("20.00 h").assertIsDisplayed()
        composeRule.onNodeWithContentDescription("Thursday, January 1, 2026. Holiday, New Year's Day")
            .assertIsDisplayed()
        capture("today-ticker-foreground-advance")

        // The day route still opens for the new today.
        composeRule.onNodeWithTag("calendar_day_2026-01-17")
            .performScrollTo()
            .performClick()
        waitForDisplayedText("Saturday, Jan 17, 2026")
        capture("today-ticker-day-route")
    }

    @Test
    fun resumeAfterAMidnightCrossingChecksImmediately() {
        // The production hourly interval: the resume path checks at once, so
        // no short tick is needed.
        setAppContent()
        waitForBalanceCard()
        waitForDisplayedText("As of today \u00b7 Jan 16, 2026")

        // Background the app (the ticker pauses), cross midnight, return.
        composeRule.activityRule.scenario.moveToState(Lifecycle.State.CREATED)
        clockDate = "2026-01-17"
        composeRule.activityRule.scenario.moveToState(Lifecycle.State.RESUMED)

        waitForDisplayedText("As of today \u00b7 Jan 17, 2026")
        composeRule.onNodeWithText("90.00 h").assertIsDisplayed()
        capture("today-ticker-resume-advance")
    }

    @Test
    fun crossingAMonthBoundaryWhileFollowingTodayMovesTheGrid() {
        setAppContentWithShortTick()
        waitForBalanceCard()
        waitForDisplayedText("As of today \u00b7 Jan 16, 2026")

        // One jump across the month boundary while following today: the
        // grid follows into the new month.
        clockDate = "2026-02-01"
        waitForDisplayedText("As of today \u00b7 Feb 1, 2026")
        composeRule.onNodeWithText("February 2026").assertIsDisplayed()
        capture("today-ticker-month-boundary")
    }

    @Test
    fun crossingAMonthBoundaryWhileBrowsingKeepsTheBrowsedMonth() {
        setAppContentWithShortTick()
        waitForBalanceCard()

        // Browse away from today's month.
        composeRule.onNodeWithTag("calendar_month_selector").performClick()
        composeRule.onNodeWithText("Choose month").assertIsDisplayed()
        composeRule.onNodeWithText("February").performClick()
        composeRule.onNodeWithText("February 2026").assertIsDisplayed()

        // Cross the month boundary: the cutoff follows today, but the
        // browsed month stays put.
        clockDate = "2026-02-01"
        waitForDisplayedText("As of today \u00b7 Feb 1, 2026")
        composeRule.onNodeWithText("February 2026").assertIsDisplayed()
        capture("today-ticker-browsed-month")
    }

    @Test
    fun confirmedHistoricalCutoffStaysFixedWhenTodayAdvances() {
        setAppContentWithShortTick()
        waitForBalanceCard()

        // Commit a historical cutoff through the picker.
        composeRule.onNodeWithTag("calendar_balance_card").performClick()
        composeRule.onNodeWithText("Balances & date").assertIsDisplayed()
        composeRule.onNodeWithText("Choose date").performClick()
        waitForPickerGrid()
        composeRule.onNodeWithTag("balance_picker_day_2026-01-13").performClick()
        composeRule.onNodeWithText("Show January 13").performClick()
        waitForDisplayedText("As of Tuesday, January 13, 2026")
        // With a custom cutoff the bottom text button is "Choose date"
        // (followsToday is off); the top-bar back icon carries the label.
        composeRule.onNodeWithContentDescription("Back to Calendar").performClick()
        // The card header drops the "As of today" label for a custom cutoff.
        waitForDisplayedText("Jan 13, 2026")

        // Today advances; the confirmed cutoff does not move.
        clockDate = "2026-01-17"
        composeRule.waitUntil(30_000) {
            dismissAnrDialogs()
            composeRule.onAllNodesWithText("Jan 13, 2026").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Jan 13, 2026").assertIsDisplayed()
        composeRule.onNodeWithText("92.00 h").assertIsDisplayed()
        assertNoText("As of today \u00b7 Jan 17, 2026")
        capture("today-ticker-confirmed-cutoff")
    }

    @Test
    fun yearOverYearDefaultsFollowTheLiveToday() {
        setAppContentWithShortTick()
        waitForBalanceCard()

        // Open Reports -> Year over year; the default day is today.
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("Month report").fetchSemanticsNodes().isNotEmpty()
        }
        dismissAnrDialogs()
        composeRule.onNodeWithTag("reports_yoy").performClick()
        composeRule.waitUntil(15_000) {
            composeRule.onAllNodesWithTag("yoy_row_2026").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNode(hasTestTag("yoy_month") and hasText("January", substring = true))
            .assertExists()
        composeRule.onNode(hasTestTag("yoy_day") and hasText("16", substring = true))
            .assertExists()
        composeRule.onNodeWithTag("yoy_row_2026").performScrollTo()
        composeRule.onNodeWithText("Jan 16, 2026", substring = true).assertIsDisplayed()

        // Advance while the screen is open: the default day and the rows
        // re-derive from the live today (the issue #126 Part A cleanup of
        // the frozen remember).
        clockDate = "2026-01-17"
        composeRule.waitUntil(30_000) {
            dismissAnrDialogs()
            composeRule.onAllNodesWithText("Jan 17, 2026", substring = true)
                .fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNode(hasTestTag("yoy_day") and hasText("17", substring = true))
            .assertExists()
        composeRule.onNodeWithTag("yoy_row_2026").performScrollTo()
        composeRule.onNodeWithText("Jan 17, 2026", substring = true).assertIsDisplayed()
        capture("today-ticker-year-over-year")
    }
}
