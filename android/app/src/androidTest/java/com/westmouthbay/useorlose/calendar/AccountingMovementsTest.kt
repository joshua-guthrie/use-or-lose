package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assert
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.core.MaintenanceBridge
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate

/**
 * ACCT-006 (H-8) on-device: the same movement replay that closes a balance
 * explains it on the phone. An eight-hour travel-comp lot earned 2026-01-20
 * with an explicit 2026-01-23 deadline forfeits once on 2026-01-24 (the
 * first ineligible day, which is also PP1's period end): the period card
 * shows "Forfeited 8.00 h", the
 * expiration row shows the first ineligible day and the disposition status,
 * and none of these reads rewrites the stored yearly file.
 */
class AccountingMovementsTest : CalendarUiTestBase() {

    companion object {
        private const val LOT_ID = "20260120-900"
        private const val EARNED = "2026-01-20"
        // The deadline ends on PP1's last day, so the generated forfeiture
        // lands on the PP1 period end (2026-01-24) — the day whose balance
        // view renders the period card.
        private const val DEADLINE = "2026-01-23"
        private const val FIRST_INELIGIBLE = "2026-01-24"
    }

    override fun fixtureAssets(): List<String> = CalendarDeveloperConfig.calendarFixtureAssets

    override fun fixtureBalanceText(): String = "90.00 h"

    private fun deviceFiles(): Map<String, String> = runBlocking {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val store = StoreCoordinator(StorePaths.forContext(context))
        (store.open() as OpenResult.Ready).snapshot.files
    }

    /** The active generation id (the pointer target), never the count. */
    private fun activeGenerationId(coordinator: StoreCoordinator): String = runBlocking {
        (coordinator.open() as OpenResult.Ready).snapshot.generationId
    }

    /** A SHA-256 digest of the FULL on-disk store tree: every generation
     *  directory file, the active pointer and any recovery/candidate
     *  files, name-ordered relative to the store root. */
    private fun storeDigest(): String {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val root = StorePaths.forContext(context)
        val digest = java.security.MessageDigest.getInstance("SHA-256")
        root.walkTopDown()
            .filter { it.isFile }
            .sortedBy { it.relativeTo(root).path }
            .forEach { file ->
                digest.update(file.relativeTo(root).path.toByteArray())
                digest.update(0.toByte())
                digest.update(file.readBytes())
            }
        return digest.digest().joinToString("") { String.format("%02x", it) }
    }

    /** One travel-comp lot earned on the frozen fixture day with an explicit
     *  early deadline, so the generated forfeiture lands 2026-01-24. */
    private fun overlayTravelLot(): StoreCoordinator {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        runBlocking {
            val snapshot = (coordinator.open() as OpenResult.Ready).snapshot
            val ledger = JSONObject(snapshot.files.getValue("leave_years/2026.json"))
            val transactions = ledger.getJSONArray("transactions")
            transactions.put(
                JSONObject()
                    .put("id", LOT_ID)
                    .put("date", EARNED)
                    .put("category", "travel_comp")
                    .put("direction", "earned")
                    .put("hours", 8.0)
                    .put("description", "")
                    .put("status", "approved")
                    .put("source", "manual")
                    .put("created_at", "$EARNED" + "T00:00:00")
                    .put("updated_at", "$EARNED" + "T00:00:00")
                    .put("expiration_date", DEADLINE)
                    .put("original_earned_date", EARNED),
            )
            ledger.put("transactions", transactions)
            val candidate = com.westmouthbay.useorlose.storage.StoreCandidate(snapshot.files)
                .put("leave_years/2026.json", ledger.toString())
            val published = coordinator.publish(candidate, snapshot.generationId, "movements-travel-lot")
            check(published is com.westmouthbay.useorlose.storage.PublishResult.Published) {
                "Seeding the travel lot failed: $published"
            }
        }
        return coordinator
    }

    private fun openBalanceFor(dateTag: String, confirmLabel: String) {
        composeRule.onNodeWithTag("calendar_balance_card").performClick()
        composeRule.onNodeWithText("Choose date").performClick()
        waitForPickerGrid()
        composeRule.onNodeWithTag(dateTag).performClick()
        composeRule.onNodeWithText(confirmLabel).performClick()
        composeRule.waitUntil(timeoutMillis = 40_000) {
            composeRule.onAllNodesWithTag("balance_period_card").fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test
    fun forfeitureAppearsOnceInThePeriodCardAndReadsNeverRewriteTheStore() {
        val coordinator = overlayTravelLot()
        val activeBefore = activeGenerationId(coordinator)
        val digestBefore = storeDigest()
        setAppContent()
        waitForBalanceCard()

        openBalanceFor("balance_picker_day_2026-01-24", "Show January 24")

        // The expanded period card explains the eight-hour drop with exactly
        // one forfeited movement; losing hours is not taking leave.
        composeRule.onNodeWithTag("balance_period_card").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 40_000) {
            composeRule.onAllNodesWithText("Forfeited 8.00 h").fetchSemanticsNodes().isNotEmpty()
        }
        assertEquals(1, composeRule.onAllNodesWithText("Forfeited 8.00 h").fetchSemanticsNodes().size)

        // The reads never move the active generation pointer and never
        // change a single stored byte.
        assertEquals(activeBefore, activeGenerationId(coordinator))
        assertEquals(digestBefore, storeDigest())
    }

    @Test
    fun periodCardShowsAVerifiedZeroForACategoryMissingFromAPresentBreakdown() {
        // A03 round-4: the overtime-only probe carries a present, empty
        // movements map beside legacy earned=8/worked=8. The card must not
        // crash and must render zero, never the gross rollup.
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        runBlocking {
            val snapshot = (coordinator.open() as OpenResult.Ready).snapshot
            val ledger = JSONObject(snapshot.files.getValue("leave_years/2026.json"))
            val transactions = ledger.getJSONArray("transactions")
            transactions.put(
                JSONObject()
                    .put("id", "20260115-950")
                    .put("date", "2026-01-15")
                    .put("category", "overtime")
                    .put("direction", "worked")
                    .put("hours", 8.0)
                    .put("description", "")
                    .put("status", "approved")
                    .put("source", "manual")
                    .put("created_at", "2026-01-15T00:00:00")
                    .put("updated_at", "2026-01-15T00:00:00"),
            )
            ledger.put("transactions", transactions)
            val candidate = com.westmouthbay.useorlose.storage.StoreCandidate(snapshot.files)
                .put("leave_years/2026.json", ledger.toString())
            val published = coordinator.publish(candidate, snapshot.generationId, "movements-overtime-worked")
            check(published is com.westmouthbay.useorlose.storage.PublishResult.Published) {
                "Seeding the overtime row failed: $published"
            }
        }
        setAppContent()
        waitForBalanceCard()

        openBalanceFor("balance_picker_day_2026-01-24", "Show January 24")
        composeRule.onNodeWithTag("balance_period_card").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 40_000) {
            composeRule.onAllNodesWithText("Overtime").fetchSemanticsNodes().isNotEmpty()
        }
        // The card renders the modern verified zero (0 earned / 0 used),
        // never the legacy gross earned=8 rollup.
        composeRule.waitUntil(timeoutMillis = 40_000) {
            composeRule.onAllNodesWithText("0.00 earned \u00b7 0.00 used").fetchSemanticsNodes().isNotEmpty()
        }
        assertTrue(
            "The card must never fall back to the gross overtime rollup",
            composeRule.onAllNodesWithText("8.00 earned \u00b7 8.00 used").fetchSemanticsNodes().isEmpty(),
        )
    }

    @Test
    fun expirationRowShowsTheFirstIneligibleDayAndTheDispositionStatus() {
        val coordinator = overlayTravelLot()
        val dependencies = createDependencies(InstrumentationRegistry.getInstrumentation().targetContext)
        val viewModel = ExpirationsViewModel(
            bridge = dependencies.bridge,
            maintenance = MaintenanceBridge(),
            store = coordinator,
            providedScope = CoroutineScope(SupervisorJob() + Dispatchers.IO),
        )
        val activeBefore = activeGenerationId(coordinator)
        val digestBefore = storeDigest()
        viewModel.begin(2026, LocalDate.parse(FIRST_INELIGIBLE))
        runBlocking { viewModel.awaitIdle() }
        composeRule.setContent { ExpirationsScreen(viewModel = viewModel, onBack = {}, onCreated = {}) }
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithTag("expiring_lot_travel_comp").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("expiring_lot_travel_comp")
            .performScrollTo()
            .assert(hasText("First ineligible day: $FIRST_INELIGIBLE"))
            .assert(hasText("Status: forfeited"))

        // The read never moves the active generation pointer and never
        // changes a single stored byte.
        assertEquals(activeBefore, activeGenerationId(coordinator))
        assertEquals(digestBefore, storeDigest())
    }
}
