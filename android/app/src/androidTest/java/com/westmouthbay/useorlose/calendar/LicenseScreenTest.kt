package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipeUp
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * Issue #106: the Settings "License" entry. The row opens a screen with the
 * repository's MIT license text verbatim (res/raw/license.txt), the back
 * arrow returns to Settings, and the Calendar tab stays highlighted as the
 * parent (#80 rule).
 */
class LicenseScreenTest : CalendarUiTestBase() {

    override fun captureDirectory(): String = "qa/I106"

    private fun openLicenseFromSettings() {
        openSettingsFromMenu()
        composeRule.waitForIdle()
        composeRule.onNodeWithTag("settings_license")
            .performScrollTo()
            .assertIsDisplayed()
        capture("settings-license-row")
        composeRule.onNodeWithTag("settings_license").performClick()
        composeRule.onNodeWithTag("license_screen").assertExists()
    }

    @Test
    fun licenseRowOpensTheMitTextAndBackReturnsToSettings() {
        setAppContent()
        waitForBalanceCard()
        openLicenseFromSettings()
        // The MIT header and the repository copyright line render at the top.
        composeRule.onNodeWithText("MIT License", substring = true).assertIsDisplayed()
        composeRule.onNodeWithText(
            "Copyright (c) 2026 Joshua Guthrie",
            substring = true,
        ).assertIsDisplayed()
        // I113: the Settings route keeps its original shape — no OK button
        // (that variant belongs to the splash flow only).
        composeRule.onNodeWithTag("license_ok").assertDoesNotExist()
        capture("license-screen")
        // The Calendar tab stays highlighted as the parent (#80 rule): the
        // license route lives under settings/, so the bar keeps the owner.
        composeRule.onNodeWithTag("tab_calendar").assertIsSelected()
        // The tail of the text is reachable by scrolling the body.
        composeRule.onNodeWithTag("license_screen").performTouchInput { swipeUp() }
        composeRule.waitForIdle()
        composeRule.onNodeWithText(
            "OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS",
            substring = true,
        ).assertIsDisplayed()
        capture("license-screen-bottom")
        // The back arrow returns to Settings.
        composeRule.onNodeWithTag("license_back").performClick()
        composeRule.onNodeWithTag("settings_license").assertExists()
    }

    @Test
    fun bundledLicenseMatchesTheRepositoryTextVerbatim() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val bundled = context.resources
            .openRawResource(com.westmouthbay.useorlose.R.raw.license)
            .bufferedReader().use { it.readText() }
        // The repository LICENSE file, byte for byte (issue #106 source of
        // truth). Kept here verbatim so a drift between the two fails the
        // test.
        val repository = """
            MIT License

            Copyright (c) 2026 Joshua Guthrie

            Permission is hereby granted, free of charge, to any person obtaining a copy
            of this software and associated documentation files (the "Software"), to deal
            in the Software without restriction, including without limitation the rights
            to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
            copies of the Software, and to permit persons to whom the Software is
            furnished to do so, subject to the following conditions:

            The above copyright notice and this permission notice shall be included in all
            copies or substantial portions of the Software.

            THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
            IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
            FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
            AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
            LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
            OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
            SOFTWARE.
        """.trimIndent() + "\n"
        assertEquals(repository, bundled)
    }
}
