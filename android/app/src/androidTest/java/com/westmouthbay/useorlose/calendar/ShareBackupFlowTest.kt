package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.Until
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StoreDigest
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Test
import java.io.File

/**
 * I16 acceptance (T-DATA-SHARE-01): Share backup produces a readable
 * schema-v1 archive with matching fields and IDs, hands it to the
 * Sharesheet as application/json, and leaves the active ledger unchanged.
 */
class ShareBackupFlowTest : CalendarUiTestBase() {

    @Test
    fun shareBackupProducesTheArchiveAndLeavesTheLedgerUnchanged() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val device = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        val before = runBlocking {
            (coordinator.open() as OpenResult.Ready).snapshot.files
        }

        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_settings").performClick()
        composeRule.onNodeWithText("Leave-year maintenance").assertIsDisplayed()
        composeRule.onNodeWithTag("settings_share_backup").performScrollTo().performClick()

        // The pre-handoff notice about leave records and comments.
        composeRule.onNodeWithTag("share_backup_notice").assertIsDisplayed()
        composeRule.onNodeWithTag("share_backup_confirm").performClick()

        // One tap opens the native Sharesheet.
        val chooser = device.wait(Until.hasObject(By.text("Share the backup")), 15_000)
        assert(chooser != null) { "The Sharesheet did not open." }

        // The share cache holds the schema-v1 archive with matching IDs.
        val directory = File(context.cacheDir, "backup")
        val deadline = System.currentTimeMillis() + 10_000L
        var artifacts: Array<File> = emptyArray()
        while (System.currentTimeMillis() < deadline && artifacts.isEmpty()) {
            artifacts = directory.listFiles { file ->
                file.isFile && file.name.startsWith("use-or-lose-backup-") && file.name.endsWith(".json")
            } ?: emptyArray()
            if (artifacts.isEmpty()) {
                Thread.sleep(200)
            }
        }
        assert(artifacts.isNotEmpty()) { "No backup artifact was written." }
        val archive = JSONObject(artifacts.first().readText(Charsets.UTF_8))
        assertEquals(1, archive.getInt("schema_version"))
        assertEquals("android", archive.getString("source_data_dir"))
        val years = archive.getJSONObject("leave_years")
        assert(years.has("2026")) { "The archive misses leave_years/2026." }
        val ids = mutableSetOf<String>()
        val rows = years.getJSONObject("2026").getJSONArray("transactions")
        for (index in 0 until rows.length()) {
            ids += rows.getJSONObject(index).getString("id")
        }
        val expectedIds = mutableSetOf<String>()
        val ledger = JSONObject(before.getValue("leave_years/2026.json"))
        val beforeRows = ledger.getJSONArray("transactions")
        for (index in 0 until beforeRows.length()) {
            expectedIds += beforeRows.getJSONObject(index).getString("id")
        }
        assertEquals(expectedIds, ids)
        // The config travels with the archive.
        assert(archive.has("config")) { "The archive misses config." }

        // The active ledger is unchanged.
        val after = runBlocking {
            (coordinator.open() as OpenResult.Ready).snapshot.files
        }
        assertEquals(
            StoreDigest.treeOfStrings(before),
            StoreDigest.treeOfStrings(after),
        )

        device.pressBack()
        device.wait(Until.gone(By.text("Share the backup")), 10_000)
    }
}
