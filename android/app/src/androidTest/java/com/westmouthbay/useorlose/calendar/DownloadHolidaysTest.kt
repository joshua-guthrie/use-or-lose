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
        // A test-local counter on the shared maintenance bridge entry
        // point: the app content runs in this process with the same
        // Chaquopy runtime, so wrapping useorlose_maintenance.maintain
        // records any download_holidays invocation at the real boundary
        // (and resets the count for this test).
        installMaintenanceCallCounter()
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
        composeRule.waitForIdle()
        // No download was requested by the link: the bridge call count is
        // ZERO, the button is still displayed and enabled, no progress or
        // completed note appeared, and the store is byte-identical (same
        // generation and files).
        assertEquals("the link must not request a holiday download", 0, maintenanceCallCount())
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

    /**
     * Installs (once) a counting wrapper around
     * `useorlose_maintenance.maintain` — the exact entry point
     * `MaintenanceBridge` calls — that tallies only `download_holidays`
     * operations and resets the tally for the current test. The wrapper
     * delegates to the original, so any real download still works; the
     * strengthened case asserts the tally stays zero.
     */
    private fun installMaintenanceCallCounter() {
        val python = com.chaquo.python.Python.getInstance()
        val builtins = python.getModule("builtins")
        // A real Python dict for the exec globals (a Java Map would be
        // rejected by exec), so the wrapper's closures resolve _m216.
        val globals = builtins.callAttr("dict")
        builtins.callAttr(
            "exec",
            """
            import useorlose_maintenance as _m216
            if not hasattr(_m216, "_i216_orig"):
                _m216._i216_orig = _m216.maintain
                _m216._i216_count = [0]

                def _i216_wrapped(payload):
                    import json as _j216
                    if _j216.loads(payload).get("operation") == "download_holidays":
                        _m216._i216_count[0] += 1
                    return _m216._i216_orig(payload)

                def _i216_read():
                    return _m216._i216_count[0]

                _m216.maintain = _i216_wrapped
                _m216._i216_read = _i216_read

            _m216._i216_count[0] = 0
            """.trimIndent(),
            globals,
        )
    }

    /** The number of download_holidays bridge calls since the reset. */
    private fun maintenanceCallCount(): Int =
        com.chaquo.python.Python.getInstance().getModule("useorlose_maintenance")
            .callAttr("_i216_read")
            .toInt()
}
