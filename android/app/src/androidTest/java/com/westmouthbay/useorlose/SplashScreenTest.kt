package com.westmouthbay.useorlose

import android.graphics.Bitmap
import android.os.Build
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
import java.io.File
import java.io.FileOutputStream

/**
 * I103: the splash shows on a fresh launch with the approved candidate 01
 * copy, OK and Back dismiss it, it self-dismisses after three foreground
 * seconds, backgrounding pauses that timer, and rotation neither re-shows a
 * dismissed splash nor dismisses a visible one. The real MainActivity is
 * the entry point, so these cover the showSplash = true wiring too.
 *
 * I113: the "MIT License" link under the version line opens the bundled
 * license overlay (the Settings License screen with an OK button at the
 * bottom) without dismissing the splash, the countdown stops while the
 * license is on screen, and the overlay's OK dismisses the splash flow into
 * the app.
 *
 * I139: the "Additional Terms of Use" link directly under the license link
 * opens the disclaimer overlay with the same behavior: the splash stays
 * visible underneath, the countdown stops while reading, and OK, the
 * top-bar arrow or system Back dismisses the splash flow into the app. The
 * overlay body is pinned against the owner-approved copy (P-D6).
 *
 * I207: the splash tagline and the splash disclaimer switch to the neutral
 * copy pinned in the I207 brief; showsApprovedCopyAndOkDismissesIntoTheApp
 * checks those literals verbatim, and capturesTheSplashWithTheDisclaimer
 * is reused for the PR evidence captures.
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

    /** The device-side directory evidence captures land in. */
    private fun captureDirectory(): String = "qa/I113"

    /** I113 evidence: the full window as a PNG under the app's files dir. */
    private fun capture(name: String, directory: String = captureDirectory()) {
        dismissAnrDialogs()
        val bitmap: Bitmap? = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.JELLY_BEAN_MR2) {
            InstrumentationRegistry.getInstrumentation().uiAutomation.takeScreenshot()
        } else {
            null
        }
        checkNotNull(bitmap) { "UiAutomation screenshot unavailable" }
        val software = bitmap.copy(Bitmap.Config.ARGB_8888, false)
        val targetDirectory = File(
            InstrumentationRegistry.getInstrumentation().targetContext.filesDir,
            directory,
        )
        targetDirectory.mkdirs()
        FileOutputStream(File(targetDirectory, "$name.png")).use { stream ->
            check(software.compress(Bitmap.CompressFormat.PNG, 100, stream)) {
                "Screenshot PNG compression failed"
            }
        }
    }

    @Test
    fun showsApprovedCopyAndOkDismissesIntoTheApp() {
        waitForSplash()
        composeRule.onNodeWithTag("splash_screen").assertIsDisplayed()
        // Splash copy table: name, neutral tagline (one string, natural
        // wrap), author, installed version, MIT License link, terms link,
        // website link, disclaimer, OK.
        composeRule.onNodeWithText("Use or Lose").assertIsDisplayed()
        composeRule.onNodeWithText("Track your leave, check your balances, and plan ahead.").assertIsDisplayed()
        composeRule.onNodeWithText("Joshua Guthrie").assertIsDisplayed()
        composeRule.onNodeWithText("Version 1.4.1").assertIsDisplayed()
        composeRule.onNodeWithTag("splash_license_link").assertIsDisplayed()
        composeRule.onNodeWithText("MIT License").assertIsDisplayed()
        // I139: the terms link sits directly under the license link and
        // reads the owner-approved link text.
        composeRule.onNodeWithTag("splash_terms_link").assertIsDisplayed()
        composeRule.onNodeWithText("Additional Terms of Use").assertIsDisplayed()
        composeRule.onNodeWithTag("splash_website_link").assertIsDisplayed()
        composeRule.onNodeWithText("https://useorloseapp.com").assertIsDisplayed()
        composeRule.onNodeWithText(
            "Use or Lose is an independent app. It is not affiliated with or endorsed by the U.S. government.\n" +
                "For the rules that apply to you, including carryover and use-or-lose limits, " +
                "see the U.S. Office of Personnel Management at https://www.opm.gov/ and your local agency HR office.",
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
    fun capturesTheSplashWithTheLicenseLink() {
        // Evidence capture only: the screenshot must happen as the first
        // action because the auto-dismiss countdown keeps running (three
        // foreground seconds). The self-dismissal itself is covered by
        // autoDismissesAfterThreeForegroundSeconds.
        waitForSplash()
        composeRule.onNodeWithTag("splash_screen").assertIsDisplayed()
        capture("splash-with-license-link")
        waitForSplashGone(timeoutMillis = 10_000)
    }

    @Test
    fun licenseLinkOpensTheLicenseAndOkLandsInTheApp() {
        waitForSplash()
        dismissAnrDialogs()
        composeRule.onNodeWithTag("splash_license_link").performClick()
        // The license overlay replaces the splash content; the splash
        // itself is still there underneath (no dismiss happened).
        composeRule.onNodeWithTag("license_screen").assertIsDisplayed()
        composeRule.onNodeWithText("MIT License", substring = true).assertIsDisplayed()
        composeRule.onNodeWithText(
            "Copyright (c) 2026 Joshua Guthrie",
            substring = true,
        ).assertIsDisplayed()
        composeRule.onNodeWithTag("license_ok").assertIsDisplayed()
        composeRule.onAllNodes(hasTestTag("splash_ok")).assertCountEquals(0)
        composeRule.onAllNodes(hasTestTag("splash_screen")).assertCountEquals(1)
        capture("splash-license-overlay")

        composeRule.onNodeWithTag("license_ok").performClick()
        waitForSplashGone()
        composeRule.waitUntil(timeoutMillis = 60_000) {
            composeRule.onAllNodes(hasTestTag("calendar_screen")).fetchSemanticsNodes().isNotEmpty() ||
                composeRule.onAllNodes(hasTestTag("welcome_setup")).fetchSemanticsNodes().isNotEmpty() ||
                composeRule.onAllNodes(hasTestTag("store_recovery")).fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test
    fun backFromTheLicenseDismissesTheSplashFlow() {
        waitForSplash()
        dismissAnrDialogs()
        composeRule.onNodeWithTag("splash_license_link").performClick()
        composeRule.onNodeWithTag("license_screen").assertIsDisplayed()
        // The splash flow is one-way: system Back from the license overlay
        // dismisses the whole flow into the app (it never returns to the
        // splash content).
        Espresso.pressBack()
        waitForSplashGone()
    }

    @Test
    fun licenseReadingPausesTheAutoDismissTimer() {
        waitForSplash()
        dismissAnrDialogs()
        composeRule.onNodeWithTag("splash_license_link").performClick()
        composeRule.onNodeWithTag("license_screen").assertIsDisplayed()
        // Well past the three-second default, the countdown must not fire
        // while the license is on screen.
        Thread.sleep(4_500)
        composeRule.onNodeWithTag("splash_screen").assertIsDisplayed()
        composeRule.onNodeWithTag("license_screen").assertIsDisplayed()
        composeRule.onNodeWithTag("license_ok").assertIsDisplayed()

        dismissAnrDialogs()
        composeRule.onNodeWithTag("license_ok").performClick()
        waitForSplashGone()
    }

    @Test
    fun termsLinkOpensTheDisclaimerAndOkLandsInTheApp() {
        waitForSplash()
        dismissAnrDialogs()
        composeRule.onNodeWithTag("splash_terms_link").performClick()
        // The disclaimer overlay replaces the splash content; the splash
        // itself is still there underneath (no dismiss happened).
        composeRule.onNodeWithTag("disclaimer_screen").assertIsDisplayed()
        composeRule.onNodeWithText("Terms of Use").assertIsDisplayed()
        // P-D6: the body is the owner-approved copy, pinned verbatim by its
        // first sentence, its old final sentence, and the new OPM source
        // pointer sentence, so later wording drift fails here.
        composeRule.onNodeWithText(
            "Use or Lose is provided for your convenience and is not a substitute for official records.",
            substring = true,
        ).assertIsDisplayed()
        composeRule.onNodeWithText(
            "You are responsible for checking the results this app shows against official sources, and you use the app at your own risk.",
            substring = true,
        ).assertIsDisplayed()
        composeRule.onNodeWithText(
            "For the rules that apply to you, including carryover and use-or-lose limits, see the U.S. Office of Personnel Management at https://www.opm.gov/ and your local agency HR office.",
            substring = true,
        ).assertIsDisplayed()
        composeRule.onNodeWithTag("disclaimer_ok").assertIsDisplayed()
        composeRule.onAllNodes(hasTestTag("splash_ok")).assertCountEquals(0)
        composeRule.onAllNodes(hasTestTag("splash_screen")).assertCountEquals(1)
        capture("splash-disclaimer-overlay", "qa/I139")

        composeRule.onNodeWithTag("disclaimer_ok").performClick()
        waitForSplashGone()
        composeRule.waitUntil(timeoutMillis = 60_000) {
            composeRule.onAllNodes(hasTestTag("calendar_screen")).fetchSemanticsNodes().isNotEmpty() ||
                composeRule.onAllNodes(hasTestTag("welcome_setup")).fetchSemanticsNodes().isNotEmpty() ||
                composeRule.onAllNodes(hasTestTag("store_recovery")).fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test
    fun backFromTheDisclaimerDismissesTheSplashFlow() {
        waitForSplash()
        dismissAnrDialogs()
        composeRule.onNodeWithTag("splash_terms_link").performClick()
        composeRule.onNodeWithTag("disclaimer_screen").assertIsDisplayed()
        // The splash flow is one-way: system Back from the disclaimer
        // overlay dismisses the whole flow into the app (it never returns
        // to the splash content).
        Espresso.pressBack()
        waitForSplashGone()
    }

    @Test
    fun disclaimerReadingPausesTheAutoDismissTimer() {
        waitForSplash()
        dismissAnrDialogs()
        composeRule.onNodeWithTag("splash_terms_link").performClick()
        composeRule.onNodeWithTag("disclaimer_screen").assertIsDisplayed()
        // Well past the three-second default, the countdown must not fire
        // while the disclaimer is on screen.
        Thread.sleep(4_500)
        composeRule.onNodeWithTag("splash_screen").assertIsDisplayed()
        composeRule.onNodeWithTag("disclaimer_screen").assertIsDisplayed()
        composeRule.onNodeWithTag("disclaimer_ok").assertIsDisplayed()

        dismissAnrDialogs()
        composeRule.onNodeWithTag("disclaimer_ok").performClick()
        waitForSplashGone()
    }

    @Test
    fun capturesTheSplashWithTheDisclaimer() {
        // Evidence capture only: the screenshot must happen as the first
        // action because the auto-dismiss countdown keeps running (three
        // foreground seconds).
        waitForSplash()
        composeRule.onNodeWithTag("splash_screen").assertIsDisplayed()
        capture("splash-with-terms-link", "qa/I139")
        waitForSplashGone(timeoutMillis = 10_000)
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
