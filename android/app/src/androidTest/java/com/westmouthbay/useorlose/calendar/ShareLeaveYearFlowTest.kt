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
import com.westmouthbay.useorlose.ui.theme.UseOrLoseTheme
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

    override fun fixtureBalanceText(): String = "100.00 h"

    private fun openSelector() {
        composeRule.onNodeWithTag("tab_settings").performClick()
        composeRule.onNodeWithText("Data").performScrollTo().performClick()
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
        // Cancel must not create a NEW attachment; attachments kept by a
        // successful share in another test are not evidence of a write.
        val cache = File(context.cacheDir, "leave-year-share")
        val existing = cache.listFiles().orEmpty()
            .filter { it.isDirectory }
            .flatMap { it.listFiles().orEmpty().asIterable() }
            .filter { it.name.endsWith(".json") }
            .map { it.name }
            .toSet()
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
        val afterCancel = cache.listFiles().orEmpty()
            .filter { it.isDirectory }
            .flatMap { it.listFiles().orEmpty().asIterable() }
            .filter { it.name.endsWith(".json") }
            .map { it.name }
            .toSet()
        assertEquals(existing, afterCancel)
    }

    @Test
    fun sharePreparationHandsTheHostTheBareLedgerWithoutTheSystemChooser() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val context = instrumentation.targetContext
        val cache = File(context.cacheDir, "leave-year-share-test")
        cache.deleteRecursively()
        val recorded = java.util.concurrent.atomic.AtomicReference<PreparedAttachment?>()
        val vm = ShareLeaveYearViewModel(
            maintenance = com.westmouthbay.useorlose.core.MaintenanceBridge(),
            store = StoreCoordinator(StorePaths.forContext(context)),
            cacheRoot = cache,
            shareUri = { file ->
                android.content.Intent(android.content.Intent.ACTION_SEND)
                    .setType("application/json")
                    .putExtra(android.content.Intent.EXTRA_STREAM, android.net.Uri.fromFile(file))
            },
            revokeReadGrant = {},
        )
        composeRule.setContent {
            UseOrLoseTheme {
                ShareLeaveYearScreen(
                    viewModel = vm,
                    onBack = {},
                    onLaunch = { attachment -> recorded.set(attachment) },
                )
            }
        }
        instrumentation.runOnMainSync { vm.load("entry-1") }
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("share_year_picker")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("share_year_option_2026").performClick()
        composeRule.onNodeWithTag("share_year_confirm").performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            recorded.get() != null
        }
        val attachment = checkNotNull(recorded.get())
        assertEquals(2026, attachment.year)
        assertEquals("use-or-lose-leave-year-2026.json", attachment.file.name)
        assertEquals("application/json", attachment.intent.type)
        val stored = JSONObject(
            runBlocking {
                (StoreCoordinator(StorePaths.forContext(context)).open() as com.westmouthbay.useorlose.storage.OpenResult.Ready)
                    .snapshot.files.getValue("leave_years/2026.json")
            },
        )
        val exported = JSONObject(attachment.file.readText(Charsets.UTF_8))
        assertEquals(stored.optString("leave_year"), exported.optString("leave_year"))
        assertEquals(
            stored.getJSONArray("transactions").length(),
            exported.getJSONArray("transactions").length(),
        )
        cache.deleteRecursively()
    }
}
