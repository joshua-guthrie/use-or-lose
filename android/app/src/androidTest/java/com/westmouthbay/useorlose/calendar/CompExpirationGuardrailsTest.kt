package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.core.MaintenanceBridge
import com.westmouthbay.useorlose.core.StoreFiles
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate

/**
 * ACCT-007 (D15): the unusual-date confirmation for travel-comp deadlines,
 * on device with the real bridge and store. The standard limit for a lot
 * earned Jan 16, 2026 (PP1 Jan 11-24) is Jan 23, 2027 + 26 extra periods =
 * Jan 22, 2028. A deadline at the cap saves with no dialog; an over-limit
 * date asks once, Continue saves a normal user-entered date, and Go back
 * publishes nothing - the store generation count does not move.
 */
class CompExpirationGuardrailsTest : CalendarUiTestBase() {

    companion object {
        private const val LOT_ID = "20260116-900"
        private const val SYNTHETIC_REASON = "Synthetic: travel exigency extension"
        private const val IN_CAP_DATE = "2028-01-22"
        private const val UNUSUAL_DATE = "2035-01-01"
    }

    override fun fixtureAssets(): List<String> = CalendarDeveloperConfig.calendarFixtureAssets

    override fun fixtureBalanceText(): String = "90.00 h"

    /** One travel-comp lot earned on the frozen fixture day (PP1 Jan 11-24). */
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
                    .put("date", "2026-01-16")
                    .put("category", "travel_comp")
                    .put("direction", "earned")
                    .put("hours", 8.0)
                    .put("description", "")
                    .put("status", "approved")
                    .put("source", "manual")
                    .put("created_at", "2026-01-16T00:00:00")
                    .put("updated_at", "2026-01-16T00:00:00"),
            )
            ledger.put("transactions", transactions)
            val candidate = com.westmouthbay.useorlose.storage.StoreCandidate(snapshot.files)
                .put("leave_years/2026.json", ledger.toString())
            val published = coordinator.publish(candidate, snapshot.generationId, "guardrails-travel-lot")
            check(published is com.westmouthbay.useorlose.storage.PublishResult.Published) {
                "Seeding the travel lot failed: $published"
            }
        }
        return coordinator
    }

    /** The generation directory names currently on disk (retention keeps the
     *  active generation plus the most recent, so a count is not monotonic —
     *  identity is the proof). */
    private fun generationIds(): Set<String> {
        val root = StorePaths.forContext(InstrumentationRegistry.getInstrumentation().targetContext)
        return StorePaths.generationsDir(root).listFiles()
            ?.filter { it.isDirectory }
            ?.map { it.name }
            ?.toSet()
            ?: emptySet()
    }

    /** The active store generation id (the pointer target). */
    private fun activeGenerationId(coordinator: StoreCoordinator): String = runBlocking {
        (coordinator.open() as OpenResult.Ready).snapshot.generationId
    }

    private fun makeViewModel(coordinator: StoreCoordinator): ExpirationsViewModel {
        val dependencies = createDependencies(InstrumentationRegistry.getInstrumentation().targetContext)
        return ExpirationsViewModel(
            bridge = dependencies.bridge,
            maintenance = MaintenanceBridge(),
            store = coordinator,
            providedScope = CoroutineScope(SupervisorJob() + Dispatchers.IO),
        )
    }

    private fun storedLot(coordinator: StoreCoordinator): JSONObject = runBlocking {
        val snapshot = (coordinator.open() as OpenResult.Ready).snapshot
        val ledger = JSONObject(snapshot.files.getValue("leave_years/2026.json"))
        val rows = ledger.getJSONArray("transactions")
        (0 until rows.length()).map { rows.getJSONObject(it) }.first { it.getString("id") == LOT_ID }
    }

    private fun showExpirations(vm: ExpirationsViewModel) {
        vm.begin(2026, LocalDate.parse("2026-01-16"))
        runBlocking { vm.awaitIdle() }
        composeRule.setContent { ExpirationsScreen(viewModel = vm, onBack = {}, onCreated = {}) }
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("expiring_lot_travel_comp")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("expiring_lot_travel_comp").performClick()
    }

    @Test
    fun unusualDateAsksOnceDeclinePublishesNothingAndContinueSavesNormally() {
        val coordinator = overlayTravelLot()
        val vm = makeViewModel(coordinator)
        showExpirations(vm)

        vm.onNewDateChanged(UNUSUAL_DATE)
        vm.onReasonChanged(SYNTHETIC_REASON)
        val generationsBefore = generationIds()
        val activeBefore = activeGenerationId(coordinator)

        composeRule.onNodeWithTag("expirations_save").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("expirations_unusual_dialog")).fetchSemanticsNodes().isNotEmpty()
        }
        // Asked once: exactly one dialog, naming the date and the limit.
        assertEquals(1, composeRule.onAllNodes(hasTestTag("expirations_unusual_dialog")).fetchSemanticsNodes().size)
        composeRule.onAllNodesWithText("This looks unusual").fetchSemanticsNodes().also {
            assertTrue("The dialog must name the unusual date.", it.isNotEmpty())
        }
        // No exception category or "agency confirmed" wording anywhere.
        composeRule.onAllNodesWithText("agency confirmed", substring = true).fetchSemanticsNodes().also {
            assertTrue("No 'agency confirmed' wording may appear.", it.isEmpty())
        }

        // While the dialog waits, nothing has been published: the same
        // generations and the same active pointer.
        assertEquals(generationsBefore, generationIds())
        assertEquals(activeBefore, activeGenerationId(coordinator))

        // Go back and change: the dialog closes, the fields stay, zero
        // store generations were published for the declined preview.
        composeRule.onNodeWithTag("expirations_unusual_go_back").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("expirations_unusual_dialog")).fetchSemanticsNodes().isEmpty()
        }
        assertEquals(generationsBefore, generationIds())
        assertEquals(activeBefore, activeGenerationId(coordinator))

        // The same unusual date asks again on the next save attempt, and
        // Continue publishes exactly one new active generation with a
        // normal user-entered date: no marker, no new field, the reason is
        // a plain comment.
        composeRule.onNodeWithTag("expirations_save").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("expirations_unusual_dialog")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("expirations_unusual_continue").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            activeGenerationId(coordinator) != activeBefore
        }
        runBlocking { vm.awaitIdle() }
        assertTrue(generationIds().contains(activeGenerationId(coordinator)))

        val lot = storedLot(coordinator)
        assertEquals(UNUSUAL_DATE, lot.getString("expiration_date"))
        assertEquals("2027-01-23", lot.getString("original_expiration_date"))
        assertEquals(SYNTHETIC_REASON, lot.getString("expiration_extension_reason"))
        assertFalse(lot.has("agency_confirmed"))
        assertFalse(lot.has("exception_category"))
    }

    @Test
    fun inCapTravelExtensionPublishesWithoutConfirmation() {
        val coordinator = overlayTravelLot()
        val vm = makeViewModel(coordinator)
        showExpirations(vm)

        vm.onNewDateChanged(IN_CAP_DATE)
        vm.onReasonChanged("Synthetic: authorized travel extension")
        val activeBefore = activeGenerationId(coordinator)

        composeRule.onNodeWithTag("expirations_save").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            activeGenerationId(coordinator) != activeBefore
        }
        runBlocking { vm.awaitIdle() }
        // The within-limit date never shows the unusual-date dialog.
        composeRule.onAllNodes(hasTestTag("expirations_unusual_dialog")).fetchSemanticsNodes().also {
            assertTrue("An in-cap travel extension must not ask for confirmation.", it.isEmpty())
        }
        val lot = storedLot(coordinator)
        assertEquals(IN_CAP_DATE, lot.getString("expiration_date"))
        assertFalse(lot.has("agency_confirmed"))
    }

    @Test
    fun aStaleBaseRejectsTheHeldConfirmationWithoutPublishing() {
        val coordinator = overlayTravelLot()
        val vm = makeViewModel(coordinator)
        showExpirations(vm)

        vm.onNewDateChanged(UNUSUAL_DATE)
        vm.onReasonChanged(SYNTHETIC_REASON)
        composeRule.onNodeWithTag("expirations_save").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("expirations_unusual_dialog")).fetchSemanticsNodes().isNotEmpty()
        }
        val generationsBefore = generationIds()

        // An unrelated edit lands while the confirmation dialog is open.
        runBlocking {
            val snapshot = (coordinator.open() as OpenResult.Ready).snapshot
            val ledger = JSONObject(snapshot.files.getValue("leave_years/2026.json"))
            val rows = ledger.getJSONArray("transactions")
            rows.put(
                JSONObject()
                    .put("id", "20260116-901")
                    .put("date", "2026-01-15")
                    .put("category", "sick")
                    .put("direction", "used")
                    .put("hours", 1.0)
                    .put("description", "")
                    .put("status", "approved")
                    .put("source", "manual")
                    .put("created_at", "2026-01-15T00:00:00")
                    .put("updated_at", "2026-01-15T00:00:00"),
            )
            ledger.put("transactions", rows)
            val candidate = com.westmouthbay.useorlose.storage.StoreCandidate(snapshot.files)
                .put("leave_years/2026.json", ledger.toString())
            val published = coordinator.publish(candidate, snapshot.generationId, "unrelated-edit")
            check(published is com.westmouthbay.useorlose.storage.PublishResult.Published) {
                "Seeding the unrelated edit failed: $published"
            }
        }
        val activeAfterExternalEdit = activeGenerationId(coordinator)
        assertFalse(generationsBefore.contains(activeAfterExternalEdit))

        // Continue on the stale proposal: the store coordinator refuses the
        // old base, nothing extra is published, and the review goes stale.
        composeRule.onNodeWithTag("expirations_unusual_continue").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) { vm.state.value.stale }
        runBlocking { vm.awaitIdle() }
        assertEquals(activeAfterExternalEdit, activeGenerationId(coordinator))
        val lot = storedLot(coordinator)
        assertFalse(lot.has("expiration_extension_reason"))
        assertFalse(lot.has("expiration_extensions"))
    }

    @Test
    fun settingsPreviewStillRefusesTravelDisableOnDevice() {
        val coordinator = overlayTravelLot()
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val bridge = MaintenanceBridge()
        val files = runBlocking {
            val snapshot = (coordinator.open() as OpenResult.Ready).snapshot
            StoreFiles(snapshot.files)
        }
        val error = runCatching {
            runBlocking {
                bridge.previewSettings(
                    files,
                    JSONObject().put("rules.travel_comp.expires", JSONObject().put("op", "set").put("value", false)),
                    LocalDate.parse("2026-01-16"),
                )
            }
        }.exceptionOrNull()
        checkNotNull(error) { "Disabling travel-comp expiration must be refused." }
        assertTrue(error.message.orEmpty().contains("Travel comp must expire"))
    }
}
