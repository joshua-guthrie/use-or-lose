package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertTextEquals
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import org.junit.Test

/**
 * I102 acceptance: the Settings screen offers the Download holidays entry
 * and the destination screen presents the OPM download action. I116 pins
 * the current-leave-year note on the screen. The actual network download is
 * exercised by the JVM wire test (HolidayDownloadBridgeTest) against a
 * local feed server and manually on the AVD; instrumentation stays offline
 * and deterministic.
 */
class DownloadHolidaysTest : CalendarUiTestBase() {

    @Test
    fun settingsRowOpensTheDownloadScreen() {
        setAppContent()
        waitForBalanceCard()
        openSettingsFromMenu()
        composeRule.onNodeWithText("Leave-year maintenance").assertIsDisplayed()
        composeRule.onNodeWithTag("settings_download_holidays").performScrollTo().performClick()
        composeRule.onNodeWithTag("download_holidays_action").assertIsDisplayed()
        composeRule.onNodeWithTag("download_holidays_body")
            .assertIsDisplayed()
            .assertTextEquals(
                "Downloads the official federal holidays from OPM for the current leave year and stores them in the holiday cache.",
            )
        composeRule.onNodeWithTag("download_holidays_back").performClick()
        composeRule.onNodeWithText("Leave-year maintenance").performScrollTo().assertIsDisplayed()
    }
}
