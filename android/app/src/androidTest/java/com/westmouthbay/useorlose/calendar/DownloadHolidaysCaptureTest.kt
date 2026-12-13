package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import org.junit.Test

/**
 * I116 evidence capture: the Download holidays screen with the
 * current-leave-year note. Renders from the pinned fixture and frozen
 * clock, then saves a PNG under the app files dir (`qa/I116/`) for
 * `adb pull` and the image-agent review.
 */
class DownloadHolidaysCaptureTest : CalendarUiTestBase() {

    override fun captureDirectory(): String = "qa/I116"

    @Test
    fun captureDownloadHolidaysScreen() {
        setAppContent()
        waitForBalanceCard()
        openSettingsFromMenu()
        composeRule.onNodeWithTag("settings_download_holidays").performScrollTo().performClick()
        composeRule.onNodeWithText(
            "Downloads the official federal holidays from OPM for the current leave year and stores them in the holiday cache.",
        ).assertIsDisplayed()
        capture("download-holidays-note")
    }
}
