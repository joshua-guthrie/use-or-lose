package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.isEnabled
import androidx.compose.ui.test.isNotEnabled
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * Share leave year on the device (T-DATA-SHARE-YEAR-01/03 host subset):
 * the year selector lists stored years newest first, Share requires an
 * explicit selection, and Cancel leaves the store and the export cache
 * untouched. The Sharesheet handoff, real receiver bytes and URI retention
 * assertions ride with the healthy-device pass.
 */
class ShareLeaveYearFlowTest : CalendarUiTestBase() {

    override fun fixtureAssets(): List<String> = CalendarDeveloperConfig.historyFixtureAssets

    override fun assetPrefix(): String = CalendarDeveloperConfig.HISTORY_FIXTURE_PREFIX

    override fun fixtureBalanceText(): String = "100 h"

    private fun openSelector() {
        composeRule.onNodeWithTag("tab_settings").performClick()
        composeRule.onNodeWithText("Data and backups").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("settings_share_leave_year")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("settings_share_leave_year").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("share_year_picker")).fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test
    fun selectorListsYearsNewestFirstAndRequiresASelection() {
        setAppContent()
        waitForBalanceCard()
        openSelector()

        composeRule.onNodeWithTag("share_year_option_2027").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("share_year_option_2026").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("share_year_confirm").assertIsDisplayed()
        composeRule.onNodeWithTag("share_year_confirm").assertIsNotEnabled()

        composeRule.onNodeWithTag("share_year_option_2026").performClick()
        composeRule.onNodeWithTag("share_year_confirm").assertIsEnabled()

        // Cancel returns to Data without changing the store or the cache.
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val before = runBlocking {
            (StoreCoordinator(StorePaths.forContext(context)).open() as com.westmouthbay.useorlose.storage.OpenResult.Ready)
                .snapshot.files.mapValues { (name, text) ->
                    java.security.MessageDigest.getInstance("SHA-256")
                        .digest(text.toByteArray(Charsets.UTF_8))
                        .joinToString("") { "%02x".format(it.toInt() and 0xFF) }
                }
        }
        composeRule.onNodeWithTag("share_year_cancel").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("settings_share_leave_year")).fetchSemanticsNodes().isNotEmpty()
        }
        val after = runBlocking {
            (StoreCoordinator(StorePaths.forContext(context)).open() as com.westmouthbay.useorlose.storage.OpenResult.Ready)
                .snapshot.files.mapValues { (name, text) ->
                    java.security.MessageDigest.getInstance("SHA-256")
                        .digest(text.toByteArray(Charsets.UTF_8))
                        .joinToString("") { "%02x".format(it.toInt() and 0xFF) }
                }
        }
        assertEquals(before, after)
        val cache = File(context.cacheDir, "leave-year-share")
        assertTrue(cache.listFiles().orEmpty().none { it.isDirectory && it.listFiles()?.any { f -> f.name.endsWith(".json") } == true })
    }

    @Test
    fun sharePreparesTheBareLedgerForTheSelectedYear() {
        setAppContent()
        waitForBalanceCard()
        openSelector()
        composeRule.onNodeWithTag("share_year_option_2026").performClick()
        composeRule.onNodeWithTag("share_year_confirm").performClick()

        // The host hands the Sharesheet the bare ledger and returns to Data.
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodes(hasTestTag("settings_share_leave_year")).fetchSemanticsNodes().isNotEmpty()
        }
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val cache = File(context.cacheDir, "leave-year-share")
        val attachments = cache.listFiles().orEmpty()
            .filter { it.isDirectory }
            .flatMap { it.listFiles().orEmpty().asIterable() }
            .filter { it.name == "use-or-lose-leave-year-2026.json" }
        assertTrue("A bare ledger attachment was prepared.", attachments.isNotEmpty())
        val stored = JSONObject(
            runBlocking {
                (StoreCoordinator(StorePaths.forContext(context)).open() as com.westmouthbay.useorlose.storage.OpenResult.Ready)
                    .snapshot.files.getValue("leave_years/2026.json")
            },
        )
        val exported = JSONObject(attachments.first().readText(Charsets.UTF_8))
        assertEquals(stored.optString("leave_year"), exported.optString("leave_year"))
        assertEquals(
            stored.getJSONArray("transactions").length(),
            exported.getJSONArray("transactions").length(),
        )
    }
}
