package com.westmouthbay.useorlose.calendar

import android.content.Intent
import android.net.Uri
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
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StoreDigest
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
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
        val directory = File(context.cacheDir, "backup")
        val existingFiles = directory.list().orEmpty().toSet()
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
        assertTrue("The Sharesheet did not open.", chooser == true)

        // The share cache holds the schema-v1 archive with matching IDs.
        val deadline = System.currentTimeMillis() + 10_000L
        var artifacts: Array<File> = emptyArray()
        while (System.currentTimeMillis() < deadline && artifacts.isEmpty()) {
            artifacts = directory.listFiles { file ->
                file.isFile && file.name.startsWith("use-or-lose-backup-") && file.extension == "json" &&
                    file.name !in existingFiles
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

    @Suppress("DEPRECATION")
    @Test
    fun eachConfirmedBackupProvidesItsOwnJsonStreamAfterTheStoreChanges() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val context = instrumentation.targetContext
        val viewModel = ShareBackupViewModel(dependencies.bridge, dependencies.store, context)
        val date = dependencies.timeSource.today()
        val path = "leave_years/2026.json"

        fun share(): Uri {
            instrumentation.runOnMainSync { viewModel.share(date) }
            val handoff = runBlocking {
                withTimeout(20_000) { viewModel.state.first { it.shareIntent != null || it.error != null } }
            }
            val chooser = checkNotNull(handoff.shareIntent) { handoff.error?.message.orEmpty() }
            val send = checkNotNull(chooser.getParcelableExtra<Intent>(Intent.EXTRA_INTENT))
            val uri = checkNotNull(send.getParcelableExtra<Uri>(Intent.EXTRA_STREAM))
            assertEquals(Intent.ACTION_SEND, send.action)
            assertEquals("application/json", send.type)
            assertEquals("application/json", context.contentResolver.getType(uri))
            assertEquals(uri, send.clipData?.getItemAt(0)?.uri)
            assertTrue(send.flags and Intent.FLAG_GRANT_READ_URI_PERMISSION != 0)
            instrumentation.runOnMainSync { viewModel.completeHandoff(chooser, started = true) }
            return uri
        }

        fun read(uri: Uri): ByteArray = checkNotNull(context.contentResolver.openInputStream(uri)).use { it.readBytes() }

        val firstGeneration = runBlocking { (dependencies.store.open() as OpenResult.Ready).snapshot }
        val first = share()
        val firstBytes = read(first)
        val revised = JSONObject(firstGeneration.files.getValue(path))
        revised.getJSONArray("transactions").put(
            JSONObject()
                .put("id", "backup-intervening-entry")
                .put("date", date.toString())
                .put("category", "annual")
                .put("direction", "used")
                .put("hours", 1.0)
                .put("status", "approved")
                .put("source", "manual"),
        )
        val secondGeneration = runBlocking {
            val candidate = StoreCandidate(firstGeneration.files).put(path, revised.toString())
            dependencies.store.publish(candidate, firstGeneration.generationId, "backup-edit") as PublishResult.Published
        }
        val second = share()

        assertNotEquals(first, second)
        assertTrue(read(first).contentEquals(firstBytes))
        val sharedRows = JSONObject(read(second).toString(Charsets.UTF_8))
            .getJSONObject("leave_years").getJSONObject("2026").getJSONArray("transactions")
        assertTrue((0 until sharedRows.length()).any { index ->
            sharedRows.getJSONObject(index).getString("id") == "backup-intervening-entry"
        })
        val current = runBlocking { (dependencies.store.open() as OpenResult.Ready).snapshot }
        assertEquals(secondGeneration.generationId, current.generationId)
    }
}
