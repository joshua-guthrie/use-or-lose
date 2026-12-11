package com.westmouthbay.useorlose.calendar

import androidx.activity.ComponentActivity
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.junit4.AndroidComposeTestRule
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.core.view.WindowInsetsCompat
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Hard rule (owner, December 6, 2026): no interactive control on any screen
 * may sit under the OS navigation controls. The tab bar applies the
 * navigation-bar insets centrally; this sweep walks the reachable screens
 * and asserts that the tabs and every visible clickable control stay
 * entirely above the system navigation area. The first-run flow asserts the
 * tabs are hidden entirely while the app has no leave year.
 */
class BottomControlsStayAboveSystemNavTest : CalendarUiTestBase() {

    private fun activity(): ComponentActivity =
        (composeRule as AndroidComposeTestRule<*, ComponentActivity>).activity

    /** The screen y-coordinate below which the OS navigation controls live. */
    private fun navRegionTop(): Float {
        val window = activity().window
        val insets = WindowInsetsCompat.toWindowInsetsCompat(window.decorView.rootWindowInsets)
        val navBottom = insets.getInsets(WindowInsetsCompat.Type.navigationBars()).bottom
        return (window.decorView.height - navBottom).toFloat()
    }

    private fun assertControlsAboveSystemNavigation() {
        composeRule.waitForIdle()
        val limit = navRegionTop()
        // 1 px rounding tolerance; anything more is a violation.
        val allowedBottom = limit + 1f
        val windowHeight = activity().window.decorView.height.toFloat()

        // Every visible clickable control must end above the nav region.
        composeRule.onAllNodes(hasClickAction()).fetchSemanticsNodes().forEach { node ->
            val bounds = node.boundsInRoot
            if (bounds.bottom <= 0f || bounds.height <= 0f) return@forEach
            val overlaps = bounds.bottom > allowedBottom && bounds.top < windowHeight
            assertTrue(
                "A clickable control (bottom ${bounds.bottom}px) overlaps the " +
                    "system navigation area (limit ${limit}px)",
                !overlaps,
            )
        }

        // The tab bar itself must sit fully above the nav controls.
        listOf("tab_calendar", "tab_reports").forEach { tag ->
            composeRule.onAllNodes(hasTestTag(tag)).fetchSemanticsNodes().forEach { node ->
                val bottom = node.boundsInRoot.bottom
                assertTrue(
                    "$tag bottom ${bottom}px exceeds the navigation limit ${limit}px",
                    bottom <= allowedBottom,
                )
            }
        }
    }

    private fun waitForTag(tag: String, timeoutMillis: Long = 20_000) {
        // A manual poll instead of composeRule.waitUntil: waitUntil reports
        // its timeout through the rule on the UI thread, bypassing any
        // test-thread try/catch and hiding diagnostics. Polling lets us
        // capture what is actually on screen when a step never appears.
        val deadline = System.currentTimeMillis() + timeoutMillis
        while (System.currentTimeMillis() < deadline) {
            dismissAnrDialogs()
            if (composeRule.onAllNodes(hasTestTag(tag)).fetchSemanticsNodes().isNotEmpty()) {
                return
            }
            Thread.sleep(250)
        }
        capture("nav-fail-$tag")
        val texts = composeRule.onAllNodes(
            androidx.compose.ui.test.SemanticsMatcher.keyIsDefined(
                androidx.compose.ui.semantics.SemanticsProperties.Text,
            ),
        ).fetchSemanticsNodes().map { node ->
            runCatching {
                node.config[androidx.compose.ui.semantics.SemanticsProperties.Text]
                    .joinToString(" ") { it.text }
            }.getOrElse { "" }
        }.filter { it.isNotEmpty() }.joinToString(" | ")
        throw AssertionError("Timed out waiting for tag '$tag'. Visible texts: $texts")
    }

    private fun waitForText(text: String, timeoutMillis: Long = 20_000) {
        val deadline = System.currentTimeMillis() + timeoutMillis
        while (System.currentTimeMillis() < deadline) {
            dismissAnrDialogs()
            if (composeRule.onAllNodesWithText(text).fetchSemanticsNodes().isNotEmpty()) {
                return
            }
            Thread.sleep(250)
        }
        throw AssertionError("Timed out waiting for text '$text'.")
    }

    private fun click(tag: String) {
        dismissAnrDialogs()
        composeRule.onNodeWithTag(tag).performClick()
    }

    private fun goBack() {
        composeRule.onNodeWithContentDescription(
            androidx.test.platform.app.InstrumentationRegistry.getInstrumentation()
                .targetContext.getString(com.westmouthbay.useorlose.R.string.back_to_calendar),
        ).performClick()
    }

    private data class Route(
        val entry: String,
        val waitTag: String? = null,
        val waitTitle: String? = null,
        val backTag: String? = null,
    )

    @Test
    fun calendarDayAndReportsKeepControlsAboveTheSystemNavigationBar() {
        setAppContent()
        waitForBalanceCard()
        assertControlsAboveSystemNavigation()

        // Day screen.
        click("calendar_day_2026-01-16")
        waitForTag("day_edit_entry")
        assertControlsAboveSystemNavigation()
        goBack()
        waitForBalanceCard()

        // Reports tab and the month report.
        click("tab_reports")
        waitForText("Month report")
        assertControlsAboveSystemNavigation()
        composeRule.onNodeWithTag("reports_month_report").performScrollTo().performClick()
        waitForTag("month_report_period_1")
        assertControlsAboveSystemNavigation()
        click("month_report_back")
        waitForText("Month report")
    }

    @Test
    fun settingsRoutesKeepControlsAboveTheSystemNavigationBar() {
        setAppContent()
        waitForBalanceCard()

        // Issue #80: Settings opens from the Calendar hamburger, not a
        // bottom tab. The open menu itself must also stay above the system
        // navigation area: wait for the popup to compose, sweep, then pick
        // Settings by its label (the reliable menu-item pattern).
        click("calendar_menu_button")
        composeRule.waitUntil(timeoutMillis = 10_000) {
            composeRule.onAllNodesWithTag("calendar_menu_settings")
                .fetchSemanticsNodes().isNotEmpty()
        }
        assertControlsAboveSystemNavigation()
        composeRule.onNodeWithText("Settings").performClick()
        waitForText("Leave-year maintenance")
        // Scroll the settings list to its end so the last rows render.
        composeRule.onNodeWithTag("settings_help").performScrollTo().assertIsDisplayed()
        assertControlsAboveSystemNavigation()

        val settingsRoutes = listOf(
            Route("settings_force", waitTitle = "Force Balance"),
            Route("settings_expirations", waitTitle = "Expiring leave"),
            Route("settings_parental", waitTitle = "Paid parental leave"),
            Route("settings_preferences", waitTitle = "Accounting preferences"),
            Route("settings_data_check", backTag = "data_check_back"),
            Route("settings_repair", backTag = "repair_back"),
            Route("settings_help", backTag = "help_back"),
        )
        for (route in settingsRoutes) {
            composeRule.onNodeWithTag(route.entry).performScrollTo().performClick()
            route.waitTag?.let { waitForTag(it) }
            route.waitTitle?.let { waitForText(it) }
            assertControlsAboveSystemNavigation()
            if (route.backTag != null) {
                click(route.backTag)
            } else {
                goBack()
            }
            waitForText("Leave-year maintenance")
        }

        // Back to Calendar.
        click("tab_calendar")
        waitForBalanceCard()
        assertControlsAboveSystemNavigation()
    }
}

/**
 * First-run behavior: with no leave year on record the Calendar, Reports
 * and Settings destinations have nothing to show, so the tab bar is hidden
 * and no control may sit under the system navigation area.
 */
class FirstRunHidesTheTabBarTest : CalendarUiTestBase() {

    override val importFixtureStore: Boolean = false

    @Test
    fun welcomeAndSetupRenderWithoutTheTabBar() {
        setAppContent()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Welcome to Use or Lose").fetchSemanticsNodes().isNotEmpty()
        }
        assertTrue(composeRule.onAllNodesWithTag("tab_calendar").fetchSemanticsNodes().isEmpty())
        assertTrue(composeRule.onAllNodesWithTag("tab_reports").fetchSemanticsNodes().isEmpty())
        assertTrue(composeRule.onAllNodesWithTag("tab_settings").fetchSemanticsNodes().isEmpty())

        composeRule.onNodeWithTag("welcome_setup").performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Set up leave year").fetchSemanticsNodes().isNotEmpty()
        }
        assertTrue(composeRule.onAllNodesWithTag("tab_calendar").fetchSemanticsNodes().isEmpty())
        // No clickable control may sit under the navigation area.
        composeRule.onNodeWithTag("setup_start_choice").performScrollTo().assertIsDisplayed()
        val window = (composeRule as AndroidComposeTestRule<*, ComponentActivity>).activity.window
        val insets = WindowInsetsCompat.toWindowInsetsCompat(window.decorView.rootWindowInsets)
        val navBottom = insets.getInsets(WindowInsetsCompat.Type.navigationBars()).bottom
        val limit = window.decorView.height - navBottom + 1f
        val windowHeight = window.decorView.height.toFloat()
        composeRule.onAllNodes(hasClickAction()).fetchSemanticsNodes().forEach { node ->
            val bounds = node.boundsInRoot
            if (bounds.bottom <= 0f || bounds.height <= 0f) return@forEach
            assertTrue(
                "A clickable control overlaps the system navigation area on first-run setup",
                !(bounds.bottom > limit && bounds.top < windowHeight),
            )
        }
    }
}
