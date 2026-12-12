package com.westmouthbay.useorlose

import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.lifecycle.Lifecycle
import androidx.test.espresso.Espresso
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.UiDevice
import com.westmouthbay.useorlose.storage.StorePaths
import org.junit.Before
import org.junit.Rule
import org.junit.Test

/**
 * I103: the splash shows on a fresh launch with the approved candidate 01
 * copy, OK and Back dismiss it, it self-dismisses after three foreground
 * seconds, backgrounding pauses that timer, and rotation neither re-shows a
 * dismissed splash nor dismisses a visible one. The real MainActivity is
 * the entry point, so these cover the showSplash = true wiring too.
 */
class SplashScreenTest {

    @get:Rule
    val composeRule = createAndroidComposeRule<MainActivity>()

    @Before
    fun resetStore() {
        // Keep the post-splash destination close to a clean first use.
        // (The activity has already launched when this runs; the splash is
        // unconditional on a fresh launch regardless of store state.)
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        StorePaths.forContext(context).deleteRecursively()
    }

    private fun dismissAnrDialogs() {
        val device = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())
        val wait = device.findObject(androidx.test.uiautomator.By.text("Wait"))
        if (wait != null) {
            runCatching { wait.click() }
        }
    }

    private fun waitForSplash() {
        composeRule.waitUntil(timeoutMillis = 15_000) {
            composeRule.onAllNodes(hasTestTag("splash_screen")).fetchSemanticsNodes().isNotEmpty()
        }
    }

    private fun waitForSplashGone(timeoutMillis: Long = 15_000) {
        composeRule.waitUntil(timeoutMillis) {
            composeRule.onAllNodes(hasTestTag("splash_screen")).fetchSemanticsNodes().isEmpty()
        }
    }

    @Test
    fun showsApprovedCopyAndOkDismissesIntoTheApp() {
        waitForSplash()
        composeRule.onNodeWithTag("splash_screen").assertIsDisplayed()
        // Candidate 01 copy table (design doc): name, two-line tagline,
        // author, installed version, website link, disclaimer, OK.
        composeRule.onNodeWithText("Use or Lose").assertIsDisplayed()
        composeRule.onNodeWithText("An Interactive\nFederal Leave Calendar").assertIsDisplayed()
        composeRule.onNodeWithText("Joshua Guthrie").assertIsDisplayed()
        composeRule.onNodeWithText("Version 0.1.0").assertIsDisplayed()
        composeRule.onNodeWithTag("splash_website_link").assertIsDisplayed()
        composeRule.onNodeWithText("useorlose.app").assertIsDisplayed()
        composeRule.onNodeWithText(
            "This project is not associated with or endorsed by the U.S. federal government.",
        ).assertIsDisplayed()
        composeRule.onNodeWithTag("splash_ok").assertIsDisplayed()

        dismissAnrDialogs()
        composeRule.onNodeWithTag("splash_ok").performClick()
        waitForSplashGone()
        // The existing startup destination reveals: Calendar for a ready
        // store, Welcome for first use, or the recovery screen.
        composeRule.waitUntil(timeoutMillis = 60_000) {
            composeRule.onAllNodes(hasTestTag("calendar_screen")).fetchSemanticsNodes().isNotEmpty() ||
                composeRule.onAllNodes(hasTestTag("welcome_setup")).fetchSemanticsNodes().isNotEmpty() ||
                composeRule.onAllNodes(hasTestTag("store_recovery")).fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test
    fun backDismisses() {
        waitForSplash()
        dismissAnrDialogs()
        Espresso.pressBack()
        waitForSplashGone()
    }

    @Test
    fun autoDismissesAfterThreeForegroundSeconds() {
        waitForSplash()
        // No interaction at all: the timer dismisses the splash.
        waitForSplashGone(timeoutMillis = 10_000)
    }

    @Test
    fun backgroundingPausesTheTimer() {
        waitForSplash()
        composeRule.activityRule.scenario.moveToState(Lifecycle.State.CREATED)
        // Four backgrounded seconds must not dismiss anything: the timer
        // only counts foreground time.
        Thread.sleep(4_000)
        composeRule.activityRule.scenario.moveToState(Lifecycle.State.RESUMED)
        composeRule.onNodeWithTag("splash_screen").assertIsDisplayed()
        // The remaining ~3 s of foreground time now runs out.
        waitForSplashGone(timeoutMillis = 10_000)
    }

    @Test
    fun dismissedSplashDoesNotReappearOnRotation() {
        waitForSplash()
        dismissAnrDialogs()
        composeRule.onNodeWithTag("splash_ok").performClick()
        waitForSplashGone()
        composeRule.activityRule.scenario.recreate()
        composeRule.waitForIdle()
        composeRule.onAllNodes(hasTestTag("splash_screen")).assertCountEquals(0)
    }

    @Test
    fun visibleSplashSurvivesRotationAndStillDismisses() {
        waitForSplash()
        composeRule.activityRule.scenario.recreate()
        composeRule.waitForIdle()
        // Rotation keeps the visible splash visible (the activity-scoped
        // ViewModel owns the flag and the paused timer) and does not
        // restart the countdown from scratch.
        composeRule.onNodeWithTag("splash_screen").assertIsDisplayed()
        waitForSplashGone(timeoutMillis = 10_000)
    }
}
