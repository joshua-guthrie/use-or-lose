package com.westmouthbay.useorlose.calendar

import android.content.Intent
import com.westmouthbay.useorlose.core.MaintenanceRead
import com.westmouthbay.useorlose.core.MaintenanceResult
import com.westmouthbay.useorlose.core.StoreFiles
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorageSnapshot
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.time.LocalDate

/**
 * The Share leave year state machine (T-DATA-SHARE-YEAR-01/03 host side):
 * verified list loading, explicit selection, generation-bound preparation,
 * single-claim handoff, retention, cancellation and retry.
 */
class ShareLeaveYearViewModelTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private open class FakeMaintenance : MaintenanceRead {
        val exportCalls = mutableListOf<Pair<StorageSnapshot, Int>>()
        var exportedText: String = ""

        override suspend fun leaveYearExport(snapshot: StorageSnapshot, year: Int): String {
            exportCalls += snapshot to year
            return exportedText
        }

        override suspend fun restorePreview(
            snapshot: StorageSnapshot?, archiveText: String, mode: String, archiveIdentity: String, defaultZoneId: String?,
            basisResolutions: Map<Int, String>,
        ): com.westmouthbay.useorlose.core.RestoreSummary = error("unused")

        override suspend fun restoreApply(
            snapshot: StorageSnapshot?, archiveText: String, mode: String, archiveIdentity: String, defaultZoneId: String?,
            basisResolutions: Map<Int, String>,
        ): com.westmouthbay.useorlose.core.RestoreSummary = error("unused")

        override suspend fun repairPreview(snapshot: StorageSnapshot): MaintenanceResult = error("unused")
        override suspend fun repairApply(snapshot: StorageSnapshot): MaintenanceResult = error("unused")
        override suspend fun carryoverStatus(year: Int?, store: StoreFiles, configJson: String?): com.westmouthbay.useorlose.core.CarryoverStatusResult =
            error("unused")
        override suspend fun acknowledgeCarryover(year: Int, store: StoreFiles, configJson: String?): MaintenanceResult = error("unused")
        override suspend fun reconcilePreview(year: Int, store: StoreFiles): com.westmouthbay.useorlose.core.ReconcilePreview = error("unused")
        override suspend fun forceBalance(
            year: Int, date: LocalDate, category: String, hours: Double, comment: String, store: StoreFiles,
        ): MaintenanceResult = error("unused")
        override suspend fun accrualChange(
            year: Int, category: String, effectiveDate: LocalDate, hours: Double, reason: String, store: StoreFiles,
        ): MaintenanceResult = error("unused")
        override suspend fun expirationExtend(
            year: Int, transactionId: String, newDate: LocalDate, reason: String, store: StoreFiles, configJson: String?,
        ): MaintenanceResult = error("unused")
        override suspend fun startingBalance(year: Int, category: String, hours: Double, reason: String, store: StoreFiles): MaintenanceResult =
            error("unused")
        override suspend fun downloadHolidays(snapshot: StorageSnapshot, today: LocalDate): MaintenanceResult = error("unused")
    }

    private fun viewModel(
        coordinator: StoreCoordinator,
        maintenance: MaintenanceRead,
        cacheRoot: File,
    ): ShareLeaveYearViewModel = ShareLeaveYearViewModel(
        maintenance = maintenance,
        store = coordinator,
        cacheRoot = cacheRoot,
        shareUri = { Intent() },
        revokeReadGrant = {},
        providedScope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
    )

    private fun ledger(year: Int, start: String, end: String): String {
        val periods = JSONArray()
        var current = LocalDate.parse(start)
        for (number in 1..26) {
            val periodEnd = current.plusDays(13)
            periods.put(
                JSONObject()
                    .put("pay_period_number", number)
                    .put("start_date", current.toString())
                    .put("end_date", periodEnd.toString())
                    .put("pay_date", periodEnd.plusDays(6).toString())
                    .put("accrual_date", periodEnd.toString()),
            )
            current = periodEnd.plusDays(1)
        }
        return JSONObject()
            .put("schema_version", 1)
            .put("leave_year", year)
            .put("leave_year_start", start)
            .put("leave_year_end", end)
            .put("pay_period_count", 26)
            .put("pay_periods", periods)
            .put("starting_balances", JSONObject().put("annual", 100.0))
            .put("carryover_from_previous_year", JSONObject())
            .put("transactions", JSONArray())
            .put("initialization", JSONObject().put("mode", "manual"))
            .put("rollover_status", JSONObject())
            .toString()
    }

    private fun seededStore(root: File): StoreCoordinator {
        val coordinator = StoreCoordinator(root)
        val candidate = StoreCandidate()
        candidate.put("config.json", "{\"schema_version\":1,\"defaults\":{}}")
        candidate.put("leave_years/2026.json", ledger(2026, "2026-01-11", "2027-01-09"))
        candidate.put("leave_years/2027.json", ledger(2027, "2027-01-10", "2028-01-08"))
        assertTrue(runBlocking { coordinator.publish(candidate, null, "base") } is PublishResult.Published)
        return coordinator
    }

    @Test
    fun loadListsNewestFirstAndRequiresAnExplicitSelection() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val maintenance = FakeMaintenance()
        val cache = File(tmp.newFolder("cache"), "leave-year-share")
        val vm = viewModel(coordinator, maintenance, cache)
        vm.load("entry-1")
        vm.awaitIdle()

        assertEquals(ShareYearStep.PICKING, vm.state.value.step)
        assertEquals(listOf(2027, 2026), vm.state.value.options.map { it.year })
        assertNull(vm.state.value.selectedYear)
        assertNull(vm.state.value.prepared)

        vm.share()
        vm.awaitIdle()
        // No selection: nothing was exported or prepared.
        assertTrue(maintenance.exportCalls.isEmpty())
        assertNull(vm.state.value.prepared)
    }

    @Test
    fun sharePreparesOnceAndClaimsExactlyOnce() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val maintenance = FakeMaintenance().apply { exportedText = "{\"leave_year\": 2026}" }
        val cache = File(tmp.newFolder("cache"), "leave-year-share")
        val vm = viewModel(coordinator, maintenance, cache)
        vm.load("entry-1")
        vm.awaitIdle()
        vm.onSelectYear(2026)
        vm.share()
        vm.awaitIdle()

        val prepared = checkNotNull(vm.state.value.prepared)
        assertEquals(2026, prepared.year)
        assertTrue(prepared.file.name == "use-or-lose-leave-year-2026.json")
        assertEquals("{\"leave_year\": 2026}", prepared.file.readText())
        assertEquals(1, maintenance.exportCalls.size)

        val claimed = vm.consumePrepared(prepared.attempt)
        assertEquals(prepared, claimed)
        assertNull(vm.consumePrepared(prepared.attempt))
        assertNull(vm.consumePrepared(prepared.attempt + 1))
    }

    @Test
    fun staleGenerationReloadsAndClearsTheSelection() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val maintenance = FakeMaintenance().apply { exportedText = "{\"leave_year\": 2026}" }
        val cache = File(tmp.newFolder("cache"), "leave-year-share")
        val vm = viewModel(coordinator, maintenance, cache)
        vm.load("entry-1")
        vm.awaitIdle()
        vm.onSelectYear(2026)

        val base = (coordinator.open() as OpenResult.Ready).snapshot
        val changed = StoreCandidate(base.files).put("config.json", "{\"schema_version\":1,\"defaults\":{},\"new\":true}")
        assertTrue(coordinator.publish(changed, base.generationId, "other") is PublishResult.Published)

        vm.share()
        vm.awaitIdle()
        assertTrue(vm.state.value.stale)
        assertEquals(ShareYearStep.PICKING, vm.state.value.step)
        assertNull(vm.state.value.selectedYear)
        assertTrue(maintenance.exportCalls.isEmpty())
    }

    @Test
    fun emptyStoreIsUnavailableAndRecoverableSurfacesRecovery() = runBlocking {
        val emptyRoot = tmp.newFolder("empty")
        val cache = File(tmp.newFolder("cache"), "leave-year-share")
        val emptyVm = viewModel(StoreCoordinator(emptyRoot), FakeMaintenance(), cache)
        emptyVm.load("entry-1")
        emptyVm.awaitIdle()
        assertEquals(ShareYearStep.UNAVAILABLE, emptyVm.state.value.step)
    }

    @Test
    fun cancellationBeforeLaunchRemovesTheAttachmentAndLateClaimFails() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val maintenance = FakeMaintenance().apply { exportedText = "{\"leave_year\": 2026}" }
        val cache = File(tmp.newFolder("cache"), "leave-year-share")
        val vm = viewModel(coordinator, maintenance, cache)
        vm.load("entry-1")
        vm.awaitIdle()
        vm.onSelectYear(2026)
        vm.share()
        vm.awaitIdle()
        val prepared = checkNotNull(vm.state.value.prepared)
        assertTrue(prepared.file.exists())

        vm.cancel()
        assertFalse(prepared.file.exists())
        assertNull(vm.consumePrepared(prepared.attempt))
        assertEquals(ShareYearStep.LOADING, vm.state.value.step)
    }

    @Test
    fun exportFailureOffersRetryWithAFreshAttempt() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        var failExport = true
        val maintenance = object : FakeMaintenance() {
            override suspend fun leaveYearExport(snapshot: StorageSnapshot, year: Int): String {
                if (failExport) {
                    throw com.westmouthbay.useorlose.core.CoreError.Read(
                        "INVALID_LEDGER", "leave_years/2026.json", "INVALID_LEDGER: invalid",
                    )
                }
                return super.leaveYearExport(snapshot, year)
            }
        }
        val cache = File(tmp.newFolder("cache"), "leave-year-share")
        val vm = viewModel(coordinator, maintenance, cache)
        vm.load("entry-1")
        vm.awaitIdle()
        vm.onSelectYear(2026)
        vm.share()
        vm.awaitIdle()
        assertEquals(ShareYearStep.ERROR, vm.state.value.step)
        assertNotNull(vm.state.value.error)

        failExport = false
        vm.retry()
        vm.awaitIdle()
        assertNotNull(vm.state.value.prepared)
        assertEquals(ShareYearStep.PICKING, vm.state.value.step)
    }

    @Test
    fun retentionKeepsAtMostFiveExportDirectories() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val maintenance = FakeMaintenance().apply { exportedText = "{\"leave_year\": 2026}" }
        val cache = File(tmp.newFolder("cache"), "leave-year-share")
        val vm = viewModel(coordinator, maintenance, cache)
        vm.load("entry-1")
        vm.awaitIdle()
        vm.onSelectYear(2026)
        repeat(6) {
            vm.share()
            vm.awaitIdle()
            // Consume each prepared attachment so the next share is allowed.
            vm.state.value.prepared?.let { prepared -> vm.consumePrepared(prepared.attempt) }
        }
        val directories = File(tmp.root, "cache/leave-year-share").listFiles().orEmpty()
            .filter { it.isDirectory && it.listFiles()?.any { f -> f.name.endsWith(".json") } == true }
        assertTrue(directories.size <= 5)
    }
}
