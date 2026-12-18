package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * I18 Phase 2 acceptance (T-DATA-REPAIR-01): the legacy-opening repair
 * normalizes only the reviewed representation, is idempotent, and keeps
 * genuine activity.
 */
class RepairFlowTest : CalendarUiTestBase() {

    @Test
    fun repairNormalizesTheLegacyOpeningAndIsIdempotent() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        // Inject a legacy opening: superseded history + a voided row, while
        // keeping one genuine row.
        runBlocking {
            val snapshot = (coordinator.open() as OpenResult.Ready).snapshot
            val ledger = JSONObject(snapshot.files.getValue("leave_years/2026.json"))
            ledger.put("starting_balance_history", JSONObject().put("annual", 100.0))
            val rows = ledger.getJSONArray("transactions")
            rows.put(
                JSONObject()
                    .put("id", "legacy-voided")
                    .put("date", "2026-01-10")
                    .put("category", "annual")
                    .put("direction", "used")
                    .put("hours", 1.0)
                    .put("status", "planned")
                    .put("void", true),
            )
            val candidate = StoreCandidate(snapshot.files)
            candidate.put("leave_years/2026.json", ledger.toString())
            coordinator.publish(candidate, expectedBase = snapshot.generationId, fingerprint = "test-legacy")
        }

        setAppContent()
        waitForBalanceCard()
        openSettingsFromMenu()
        composeRule.onNodeWithTag("settings_repair").performScrollTo().performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("repair_apply").fetchSemanticsNodes().isNotEmpty()
        }
        // A17: the preview rows keep each file path and its action intact.
        composeRule.exactTextNode("leave_years/2026.json")
            .assertTextFits("leave_years/2026.json", maxLines = 1)
        composeRule.onAllNodesWithText("will normalize").onFirst()
            .assertTextFits("will normalize", maxLines = 1)
        composeRule.onNodeWithTag("repair_apply").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("repair_done").fetchSemanticsNodes().isNotEmpty()
        }
        val after = runBlocking {
            (coordinator.open() as OpenResult.Ready).snapshot.files
        }
        val repaired = JSONObject(after.getValue("leave_years/2026.json"))
        assertFalse(repaired.has("starting_balance_history"))
        val ids = (0 until repaired.getJSONArray("transactions").length())
            .map { repaired.getJSONArray("transactions").getJSONObject(it).getString("id") }
        assertFalse(ids.contains("legacy-voided"))
        assertTrue(ids.contains("20260116-001"))
        // Idempotent: a second repair run finds nothing.
        composeRule.onNodeWithTag("repair_back").performClick()
        composeRule.onNodeWithTag("settings_repair").performScrollTo().performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("repair_nothing").fetchSemanticsNodes().isNotEmpty()
        }
    }
}
