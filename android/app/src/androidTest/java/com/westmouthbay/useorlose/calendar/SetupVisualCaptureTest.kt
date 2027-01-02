package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.ExperimentalTestApi
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextClearance
import androidx.compose.ui.test.performImeAction
import androidx.compose.ui.test.performTextInput
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreBridge
import com.westmouthbay.useorlose.core.TimeSource
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import org.junit.Test

/**
 * Evidence captures for the I06 setup screens, rendered from an empty store
 * with the frozen clock, for the image-agent mockup comparison. The I277
 * cases capture the new accrual-rate selectors, their open menus, the Custom
 * error state, and the corrected review.
 */
class SetupVisualCaptureTest : CalendarUiTestBase() {

    override val importFixtureStore: Boolean = false

    override fun captureDirectory(): String = "qa/I277"

    private fun waitForWelcome() {
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Welcome to Use or Lose").fetchSemanticsNodes().isNotEmpty()
        }
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureWelcome() {
        setAppContent()
        waitForWelcome()
        capture("setup-welcome")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureSetupMethod() {
        setAppContent()
        waitForWelcome()
        composeRule.onNodeWithTag("welcome_setup").performClick()
        capture("setup-method")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureSetupStartForm() {
        setAppContent()
        waitForWelcome()
        composeRule.onNodeWithTag("welcome_setup").performClick()
        composeRule.onNodeWithTag("setup_start_choice").performScrollTo().performClick()
        composeRule.onNodeWithTag("setup_opening_annual").performScrollTo().performTextClearance()
        composeRule.onNodeWithTag("setup_opening_annual").performScrollTo().performTextInput("100")
        composeRule.onNodeWithTag("setup_opening_sick").performScrollTo().performTextClearance()
        composeRule.onNodeWithTag("setup_opening_sick").performScrollTo().performTextInput("20")
        composeRule.onNodeWithTag("setup_opening_sick").performScrollTo().performImeAction()
        capture("setup-start-form")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureSetupTodayAndReview() {
        dependencies = AppDependencies(
            bridge = CoreBridge(com.chaquo.python.Python.getInstance()),
            store = StoreCoordinator(
                StorePaths.forContext(
                    androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext,
                ),
            ),
            timeSource = TimeSource.fixed("2026-02-10"),
            displaySettings = CalendarDisplaySettings(),
            appContext = androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext,
        )
        setAppContent()
        waitForWelcome()
        composeRule.onNodeWithTag("welcome_setup").performClick()
        composeRule.onNodeWithTag("setup_today_choice").performScrollTo().performClick()
        composeRule.onNodeWithTag("setup_today_annual").performScrollTo().performTextClearance()
        composeRule.onNodeWithTag("setup_today_annual").performScrollTo().performTextInput("80")
        composeRule.onNodeWithTag("setup_today_sick").performScrollTo().performTextClearance()
        composeRule.onNodeWithTag("setup_today_sick").performScrollTo().performTextInput("24")
        composeRule.onNodeWithTag("setup_today_credit").performScrollTo().performTextClearance()
        composeRule.onNodeWithTag("setup_today_credit").performScrollTo().performTextInput("2.25")
        composeRule.onNodeWithTag("setup_today_credit").performScrollTo().performImeAction()
        capture("setup-today-form")

        composeRule.onNodeWithTag("setup_review_action").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Review 2026 leave year").fetchSemanticsNodes().isNotEmpty()
        }
        capture("setup-today-review")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureSetupRateMethodAndMenus() {
        setAppContent()
        waitForWelcome()
        composeRule.onNodeWithTag("welcome_setup").performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Jan 11, 2026").fetchSemanticsNodes().isNotEmpty()
        }
        capture("method")
        // Open the annual menu with its four choices.
        composeRule.onNodeWithTag("setup_annual_rate").performScrollTo().performClick()
        composeRule.waitForIdle()
        capture("annual-options")
        pressBack()
        // Open the sick menu with its two choices.
        composeRule.onNodeWithTag("setup_sick_rate").performScrollTo().performClick()
        composeRule.waitForIdle()
        capture("sick-options")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureCustomErrorAndCorrectedReview() {
        setAppContent()
        waitForWelcome()
        composeRule.onNodeWithTag("welcome_setup").performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Jan 11, 2026").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("setup_annual_rate").performScrollTo().performClick()
        composeRule.onNodeWithTag("setup_annual_option_custom").performClick()
        composeRule.onNodeWithTag("setup_annual_custom").performScrollTo().performTextClearance()
        composeRule.onNodeWithTag("setup_annual_custom").performScrollTo().performTextInput("six")
        composeRule.onNodeWithTag("setup_start_choice").performScrollTo().performClick()
        composeRule.onNodeWithText("Start-of-year balances").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("setup_review_action").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Enter valid nonnegative hours per period.")
                .fetchSemanticsNodes().isNotEmpty()
        }
        capture("custom-error")
        // Correct the value to a preset and reach the review.
        composeRule.onNodeWithTag("setup_annual_rate").performScrollTo().performClick()
        composeRule.onNodeWithTag("setup_annual_option_six").performClick()
        composeRule.onNodeWithTag("setup_review_action").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Review 2026 leave year").fetchSemanticsNodes().isNotEmpty()
        }
        capture("review")
    }
}
