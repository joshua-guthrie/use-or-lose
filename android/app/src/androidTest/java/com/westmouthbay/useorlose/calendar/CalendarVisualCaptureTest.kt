package com.westmouthbay.useorlose.calendar

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.ExperimentalComposeUiApi
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.ExperimentalTestApi
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipeUp
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.ui.UseOrLoseApp
import com.westmouthbay.useorlose.ui.theme.UseOrLoseTheme
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Evidence captures for the I05-02 visual loop. Each state renders from the
 * pinned fixture and frozen clock, then saves a PNG under the app files dir
 * (`qa/I05-02/`) for `adb pull` and the image-agent mockup comparison.
 */
class CalendarVisualCaptureTest : CalendarUiTestBase() {

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureCalendarMainLight() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithText("A \u22128").assertExists()
        capture("calendar-main")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureCalendarMenuOpen() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_menu_button").performClick()
        composeRule.onNodeWithText("Today").assertExists()
        composeRule.onNodeWithText("Settings").assertExists()
        capture("calendar-menu")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureSettingsViaHamburger() {
        // Issue #80: the Settings screen opens from the Calendar hamburger
        // and the bottom bar now shows only Calendar · Reports.
        setAppContent()
        waitForBalanceCard()
        openSettingsFromMenu()
        composeRule.onNodeWithText("Leave-year maintenance").assertIsDisplayed()
        capture("settings-via-hamburger")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureReportsWithTwoTabs() {
        // Issue #80: Reports keeps its own top bar and shows the two-tab
        // bottom bar (no Settings tab anywhere).
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Month report").fetchSemanticsNodes().isNotEmpty()
        }
        capture("reports-two-tabs")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureSettingsScrolledToBottom() {
        // Issue #80 follow-up: the Settings screen scrolled to its last
        // row proves the content clears the bottom bar with a visible
        // gap, and the Calendar tab stays highlighted as the parent.
        setAppContent()
        waitForBalanceCard()
        openSettingsFromMenu()
        composeRule.onNodeWithText("Leave-year maintenance").assertIsDisplayed()
        composeRule.onNodeWithTag("settings_help").performScrollTo().assertIsDisplayed()
        // performScrollTo stops as soon as the row is visible, leaving the
        // content's bottom clearance unscrolled; a swipe takes the scroll
        // to its real end, where the clearance shows.
        composeRule.onNodeWithTag("settings_help").performTouchInput {
            swipeUp()
            swipeUp()
        }
        composeRule.waitForIdle()
        // The Help row's bottom corners must sit clearly above the bottom
        // bar's top edge: the scroll content's 24dp bottom clearance plus
        // the row's own vertical margins. The image agent flagged the
        // flush edge; the assertion pins the fix.
        val helpBottom = composeRule.onNodeWithTag("settings_help")
            .fetchSemanticsNode().boundsInRoot.bottom
        val barTop = composeRule.onNodeWithTag("bottom_bar")
            .fetchSemanticsNode().boundsInRoot.top
        val minimumGap = with(composeRule.density) { 20.dp.toPx() }
        assertTrue(
            "The last Settings row must clear the bottom bar with a visible gap " +
                "(help bottom ${helpBottom}px vs bar top ${barTop}px, minimum ${minimumGap}px)",
            helpBottom <= barTop - minimumGap,
        )
        capture("settings-scrolled-to-bottom")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureCalendarMonthPicker() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_month_selector").performClick()
        composeRule.onNodeWithText("Choose month").assertExists()
        capture("calendar-month-picker")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureCalendarDayRoute() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_day_2026-01-16").performClick()
        composeRule.onNodeWithText("Edit day").assertIsDisplayed()
        capture("calendar-day-2026-01-16")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureFullListMode() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_full_list_toggle").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Thursday, January 1").fetchSemanticsNodes().isNotEmpty()
        }
        capture("calendar-full-list")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureBalancesAll() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_balance_card").performClick()
        composeRule.onNodeWithText("Balances & date").assertIsDisplayed()
        capture("balances-all")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureBalanceDatePicker() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_balance_card").performClick()
        composeRule.onNodeWithText("Choose date").performClick()
        waitForPickerGrid()
        composeRule.onNodeWithText("Nearby pay-period ends").assertIsDisplayed()
        capture("balance-date-picker")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureBalancesPeriod() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_balance_card").performClick()
        composeRule.onNodeWithText("Choose date").performClick()
        waitForPickerGrid()
        composeRule.onNodeWithTag("balance_picker_day_2026-01-24").performClick()
        composeRule.onNodeWithText("Show January 24").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("balance_period_card"), useUnmergedTree = true)
                .fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("balance_period_card", useUnmergedTree = true).performClick()
        composeRule.onNodeWithText("Jan 11\u201324 \u00b7 Pay date Jan 30.")
            .performScrollTo()
            .assertIsDisplayed()
        capture("balances-period")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureBalancesProjected() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_balance_card").performClick()
        composeRule.onNodeWithText("Choose date").performClick()
        waitForPickerGrid()
        composeRule.onNodeWithTag("balance_picker_day_2026-01-22").performClick()
        composeRule.onNodeWithText("Show January 22").performClick()
        composeRule.onNodeWithText("Projected balance", substring = true).assertIsDisplayed()
        capture("balances-projected")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureCalendarMainDark() {
        composeRule.setContent {
            UseOrLoseTheme(darkTheme = true) {
                UseOrLoseApp(dependencies)
            }
        }
        waitForBalanceCard()
        capture("calendar-main-dark")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureCalendarThreeEntriesLight() {
        // Issue #56: January 24 with the two accruals plus a seeded third
        // entry renders all three tile lines.
        seedExtraTransaction("2026-01-24", "20260124-090", "annual", "used", 1.25)
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithText("A \u22121.25").assertExists()
        capture("calendar-three-entries")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureCalendarThreeEntriesDark() {
        seedExtraTransaction("2026-01-24", "20260124-090", "annual", "used", 1.25)
        composeRule.setContent {
            UseOrLoseTheme(darkTheme = true) {
                UseOrLoseApp(dependencies)
            }
        }
        waitForBalanceCard()
        composeRule.onNodeWithText("A \u22121.25").assertExists()
        capture("calendar-three-entries-dark")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureCalendarThreeEntriesSystemLight() {
        // The coordinator's visual loop: the system palette (the capture
        // harness forces light mode) with three seeded entries on
        // January 24.
        seedExtraTransaction("2026-01-24", "20260124-090", "annual", "used", 1.25)
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithText("A \u22121.25").assertExists()
        runCatching {
            composeRule.onNodeWithTag("calendar_day_2026-01-24").performScrollTo()
        }
        composeRule.waitForIdle()
        capture("calendar-three-entries-system-light")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureCalendarFourEntriesSystemLight() {
        // Four entries in the system (light) palette: three tile lines
        // plus the "+1" overflow at the issue #56 threshold.
        seedExtraTransaction("2026-01-24", "20260124-090", "annual", "used", 1.25)
        seedExtraTransaction("2026-01-24", "20260124-091", "annual", "used", 0.5)
        setAppContent()
        waitForBalanceCard()
        runCatching {
            composeRule.onNodeWithTag("calendar_day_2026-01-24").performScrollTo()
        }
        composeRule.waitForIdle()
        assertTileLineDisplayed("+1")
        capture("calendar-four-entries-system-light")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureCalendarLargeTextThreeEntries() {
        // The system font scale (raised by the capture harness) grows the
        // surrounding UI; the grid locks its own font scale and scrolls
        // instead of clipping. Scroll January 24 into view and capture.
        seedExtraTransaction("2026-01-24", "20260124-090", "annual", "used", 1.25)
        setAppContent()
        waitForBalanceCard()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithTag("calendar_day_2026-01-24")
                .fetchSemanticsNodes().isNotEmpty()
        }
        // No-op when the grid still fills the space; otherwise scrolls the
        // cell into view.
        runCatching {
            composeRule.onNodeWithTag("calendar_day_2026-01-24").performScrollTo()
        }
        composeRule.waitForIdle()
        capture("calendar-large-text-three-entries")
    }

    @OptIn(ExperimentalTestApi::class, ExperimentalComposeUiApi::class)
    @Test
    fun captureCalendarMainLargeText() {
        composeRule.setContent {
            val current = LocalDensity.current
            CompositionLocalProvider(
                LocalDensity provides Density(current.density, fontScale = 2f),
            ) {
                UseOrLoseTheme {
                    UseOrLoseApp(dependencies)
                }
            }
        }
        waitForBalanceCard()
        capture("calendar-main-large-text")
    }
}

/**
 * Marker-fixture captures: the January 2027 collision grid and the day route
 * that names all four events.
 */
class CalendarMarkersCaptureTest : CalendarUiTestBase() {

    override fun fixtureAssets(): List<String> = CalendarDeveloperConfig.markerFixtureAssets

    override fun assetPrefix(): String = CalendarDeveloperConfig.MARKER_FIXTURE_PREFIX

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureJanuary2027Collision() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_month_selector").performClick()
        composeRule.onNodeWithText("Calendar year").performClick()
        composeRule.onNodeWithText("2027").performClick()
        composeRule.onNodeWithText("January").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("January 2027").fetchSemanticsNodes().isNotEmpty()
        }
        capture("calendar-markers-jan-2027")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureJanuary9DayRoute() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_month_selector").performClick()
        composeRule.onNodeWithText("Calendar year").performClick()
        composeRule.onNodeWithText("2027").performClick()
        composeRule.onNodeWithText("January").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("January 2027").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("calendar_day_2027-01-09").performClick()
        composeRule.onNodeWithText("Saturday, Jan 9, 2027").assertIsDisplayed()
        capture("calendar-markers-day-2027-01-09")
    }
}

/**
 * Fake-bridge captures for the layout doubles: the ten-balance card/list
 * and the unavailable state.
 */
class BalanceVisualCaptureTest : BalanceLayoutTest() {

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureTenBalancesAll() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_balance_card").performClick()
        composeRule.onNodeWithText("10 balances").assertIsDisplayed()
        capture("balances-ten")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureBalancesUnavailable() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_balance_card").performClick()
        bridge.failBalances = true
        composeRule.onNodeWithText("Choose date").performClick()
        waitForPickerGrid()
        composeRule.onNodeWithTag("balance_picker_day_2026-01-22").performClick()
        composeRule.onNodeWithText("Show January 22").performClick()
        composeRule.onNodeWithText("Balance unavailable").assertIsDisplayed()
        capture("balances-unavailable")
    }
}
