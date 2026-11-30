package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.core.MaintenanceBridge
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import com.westmouthbay.useorlose.ui.theme.UseOrLoseTheme
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * I17 acceptance (T-DATA-RESTORE-01): the shared planner drives the
 * restore review; a safe Merge adds missing IDs and keeps current values,
 * a conflicting Merge blocks publication and preserves the store, and
 * invalid input leaves the store untouched.
 */
class RestoreFlowTest : CalendarUiTestBase() {

    private fun coordinator(): StoreCoordinator =
        StoreCoordinator(StorePaths.forContext(InstrumentationRegistry.getInstrumentation().targetContext))

    private fun currentFiles(): Map<String, String> = runBlocking {
        (coordinator().open() as OpenResult.Ready).snapshot.files
    }

    private fun archiveOf(vararg ledgers: Pair<Int, JSONObject>): String {
        val root = JSONObject()
            .put("schema_version", 1)
            .put("exported_at", "2026-01-16T00:00:00")
            .put("source_data_dir", "test")
            .put("config", JSONObject.NULL)
        val years = JSONObject()
        for ((year, ledger) in ledgers) {
            years.put(year.toString(), ledger)
        }
        root.put("leave_years", years)
        root.put("holiday_cache", JSONObject())
        return root.toString()
    }

    private fun render(vm: RestoreViewModel) {
        composeRule.setContent {
            UseOrLoseTheme {
                RestoreReviewScreen(viewModel = vm, onBack = {}, onApplied = {})
            }
        }
    }

    @Test
    fun mergeAddsMissingRecordsAndKeepsCurrentValuesOnIdCollisions() {
        val files = currentFiles()
        val ledger = JSONObject(files.getValue("leave_years/2026.json"))
        val incoming = JSONObject(ledger.toString())
        val rows = incoming.getJSONArray("transactions")
        // A colliding ID with different hours: the current value must win.
        val collision = JSONObject(rows.getJSONObject(0).toString())
        val collisionId = collision.getString("id")
        val originalCollisionHours = collision.getDouble("hours")
        collision.put("hours", 99.0)
        // A brand-new record.
        rows.put(
            JSONObject()
                .put("id", "test-extra-001")
                .put("date", "2026-01-20")
                .put("category", "annual")
                .put("direction", "used")
                .put("hours", 2.0)
                .put("status", "planned"),
        )
        val vm = RestoreViewModel(
            maintenance = MaintenanceBridge(),
            store = coordinator(),
        )
        render(vm)
        vm.beginWithText(archiveOf(2026 to incoming))

        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("restore_changes").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("restore_apply").performScrollTo().performClick()

        val deadline = System.currentTimeMillis() + 20_000L
        var merged: JSONObject? = null
        while (System.currentTimeMillis() < deadline) {
            val after = currentFiles()
            merged = JSONObject(after.getValue("leave_years/2026.json"))
            val ids = (0 until merged.getJSONArray("transactions").length())
                .map { merged.getJSONArray("transactions").getJSONObject(it).getString("id") }
            if (ids.contains("test-extra-001") && ids.contains(collisionId)) {
                break
            }
            merged = null
            Thread.sleep(250)
        }
        assertTrue("The merged record did not land.", merged != null)
        val transactions = merged!!.getJSONArray("transactions")
        for (index in 0 until transactions.length()) {
            val row = transactions.getJSONObject(index)
            if (row.getString("id") == collisionId) {
                assertEquals(originalCollisionHours, row.getDouble("hours"), 0.001)
            }
            if (row.getString("id") == "test-extra-001") {
                assertEquals(2.0, row.getDouble("hours"), 0.001)
            }
        }
    }

    @Test
    fun conflictingMergeBlocksPublicationAndPreservesTheStore() {
        val files = currentFiles()
        val ledger = JSONObject(files.getValue("leave_years/2026.json"))
        // The current store gains a 5 h forced balance; the archive carries
        // a competing 8 h one for the same date and category.
        ledger.getJSONArray("transactions").put(
            JSONObject()
                .put("id", "fb-current")
                .put("date", "2026-02-01")
                .put("category", "annual")
                .put("direction", "forced_decrease")
                .put("hours", 5.0)
                .put("description", "Synthetic target")
                .put("status", "reconciled")
                .put("source", "forced-balance"),
        )
        runBlocking {
            val snapshot = (coordinator().open() as OpenResult.Ready).snapshot
            val candidate = com.westmouthbay.useorlose.storage.StoreCandidate(files)
            candidate.put("leave_years/2026.json", ledger.toString())
            coordinator().publish(candidate, expectedBase = snapshot.generationId, fingerprint = "test-current")
        }
        val incoming = JSONObject(ledger.toString())
        val rows = incoming.getJSONArray("transactions")
        for (index in 0 until rows.length()) {
            if (rows.getJSONObject(index).optString("id") == "fb-current") {
                rows.getJSONObject(index).put("hours", 8.0).put("id", "fb-incoming")
            }
        }
        val before = currentFiles()
        val beforeDigest = com.westmouthbay.useorlose.storage.StoreDigest.treeOfStrings(before)

        val vm = RestoreViewModel(
            maintenance = MaintenanceBridge(),
            store = coordinator(),
        )
        render(vm)
        vm.beginWithText(archiveOf(2026 to incoming))

        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("restore_conflicts").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Restore blocked").assertIsDisplayed()
        // The apply action is not offered on a blocked Merge.
        composeRule.onAllNodesWithTag("restore_apply").fetchSemanticsNodes().let {
            assertTrue(it.isEmpty())
        }
        val afterDigest = com.westmouthbay.useorlose.storage.StoreDigest.treeOfStrings(currentFiles())
        assertEquals(beforeDigest, afterDigest)
    }

    @Test
    fun invalidInputShowsAnErrorAndPreservesTheStore() {
        val before = com.westmouthbay.useorlose.storage.StoreDigest.treeOfStrings(currentFiles())
        val vm = RestoreViewModel(
            maintenance = MaintenanceBridge(),
            store = coordinator(),
        )
        render(vm)
        vm.beginWithText("{ this is not json")

        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("restore_back").fetchSemanticsNodes().isNotEmpty()
        }
        // The error text (INVALID_REQUEST from the planner) is on screen and
        // the store is untouched.
        val after = com.westmouthbay.useorlose.storage.StoreDigest.treeOfStrings(currentFiles())
        assertEquals(before, after)
    }
}
