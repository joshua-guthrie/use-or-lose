package com.westmouthbay.useorlose.calendar

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.platform.UriHandler
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertTextEquals
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performFirstLinkClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.text.LinkAnnotation
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import com.westmouthbay.useorlose.ui.UseOrLoseApp
import com.westmouthbay.useorlose.ui.theme.UseOrLoseTheme
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Test

/** The pinned OPM Federal Holidays destination from the I216 brief. */
private const val OPM_FEDERAL_HOLIDAYS_EXPECTED_URL =
    "https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/"

/** Records every URI the app hands to the platform URI handler. */
private class RecordingHolidaysUriHandler : UriHandler {
    val uris = mutableListOf<String>()
    override fun openUri(uri: String) {
        uris += uri
    }
}

/**
 * I102 acceptance: the Settings screen offers the Download holidays entry
 * and the destination screen presents the OPM download action. I116 pins
 * the current-leave-year note on the screen. I216 adds the display-only
 * OPM Federal Holidays link between the note and the download action. The
 * actual network download is exercised by the JVM wire test
 * (HolidayDownloadBridgeTest) against a local feed server and manually on
 * the AVD; instrumentation stays offline and deterministic.
 */
class DownloadHolidaysTest : CalendarUiTestBase() {

    /** The harness content with a recording URI handler (issue #216 link). */
    private fun setAppContentWithUriHandler(handler: UriHandler) {
        dismissAnrDialogs()
        composeRule.setContent {
            UseOrLoseTheme {
                CompositionLocalProvider(LocalUriHandler provides handler) {
                    UseOrLoseApp(dependencies)
                }
            }
        }
    }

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

    @Test
    fun opmLinkOpensThePinnedHolidaysPageWithoutStartingADownload() {
        val opened = RecordingHolidaysUriHandler()
        setAppContentWithUriHandler(opened)
        waitForBalanceCard()
        openSettingsFromMenu()
        composeRule.onNodeWithTag("settings_download_holidays").performScrollTo().performClick()
        // The store state and the enabled action BEFORE the link is used:
        // a download would disable the button, show progress or
        // completion, and publish a new store generation.
        val storeBefore = storeState()
        composeRule.onNodeWithTag("download_holidays_action")
            .assertIsDisplayed()
            .assertIsEnabled()
        // The whole label is one annotated link span; activating it through
        // the real link semantics hands exactly the pinned OPM holidays URL
        // to the platform URI handler.
        composeRule.onNodeWithTag("download_holidays_opm_link")
            .performFirstLinkClick {
                (it.item as? LinkAnnotation.Url)?.url == OPM_FEDERAL_HOLIDAYS_EXPECTED_URL
            }
        assertEquals(listOf(OPM_FEDERAL_HOLIDAYS_EXPECTED_URL), opened.uris)
        // No download was requested by the link: the button is still
        // displayed and enabled, no progress or completed note appeared,
        // and the store is byte-identical (same generation and files).
        composeRule.onNodeWithTag("download_holidays_action")
            .assertIsDisplayed()
            .assertIsEnabled()
        composeRule.onAllNodes(
            SemanticsMatcher.keyIsDefined(SemanticsProperties.ProgressBarRangeInfo),
        ).assertCountEquals(0)
        composeRule.onAllNodesWithTag("download_holidays_done").assertCountEquals(0)
        assertEquals(storeBefore, storeState())
        // Back still returns to Leave-year maintenance.
        composeRule.onNodeWithTag("download_holidays_back").performClick()
        composeRule.onNodeWithText("Leave-year maintenance").performScrollTo().assertIsDisplayed()
    }

    /**
     * The active store generation id and the full file map — the
     * immutability oracle for "no download was requested" (I219-REV-03
     * established that repeated reads never mutate the store).
     */
    private fun storeState(): Pair<String, Map<String, String>> {
        val context = androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        val snapshot = (runBlocking { coordinator.open() } as OpenResult.Ready).snapshot
        return snapshot.generationId to snapshot.files
    }
}
