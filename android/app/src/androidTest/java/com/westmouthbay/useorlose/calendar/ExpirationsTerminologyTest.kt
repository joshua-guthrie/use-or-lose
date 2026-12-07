package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasTestTag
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
import org.junit.Test

/**
 * The nonextendable-lot copy gate (terminology admission): a PPL expiring lot
 * explains itself with the frozen Leave Category wording and offers no
 * extension action.
 */
class ExpirationsTerminologyTest : CalendarUiTestBase() {

    override fun fixtureAssets(): List<String> = CalendarDeveloperConfig.calendarFixtureAssets

    override fun fixtureBalanceText(): String = "90.00 h"

    private fun overlayPplGrant() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        runBlocking {
            val opened = coordinator.open() as OpenResult.Ready
            val snapshot = opened.snapshot
            val ledger = JSONObject(snapshot.files.getValue("leave_years/2026.json"))
            val transactions = ledger.getJSONArray("transactions")
            transactions.put(
                JSONObject()
                    .put("id", "20260111-900")
                    .put("date", "2026-01-11")
                    .put("category", "ppl")
                    .put("direction", "earned")
                    .put("hours", 480.0)
                    .put("description", "")
                    .put("status", "approved")
                    .put("source", "manual")
                    .put("scheduled_weekly_hours", 40.0),
            )
            ledger.put("transactions", transactions)
            val candidate = StoreCandidate(snapshot.files).put("leave_years/2026.json", ledger.toString())
            coordinator.publish(candidate, snapshot.generationId, "terminology-ppl-grant")
        }
    }

    @Test
    fun nonextendableLotExplainsLeaveCategory() {
        overlayPplGrant()
        setAppContent()
        waitForBalanceCard()

        composeRule.onNodeWithTag("tab_settings").performClick()
        composeRule.onNodeWithTag("settings_expirations").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("expiring_lot_ppl")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("expiring_lot_ppl").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Extensions are disabled for this leave category.")
                .fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onAllNodesWithText("Extensions are disabled for this leave category.").onFirst()
            .assertIsDisplayed()
        composeRule.onAllNodes(hasTestTag("expirations_save")).fetchSemanticsNodes().also {
            assert(it.isEmpty()) { "A nonextendable lot must not offer a save action." }
        }
    }
}
