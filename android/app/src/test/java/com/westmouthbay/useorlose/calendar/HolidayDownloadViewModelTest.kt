package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.MaintenanceRead
import com.westmouthbay.useorlose.core.MaintenanceResult
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorageSnapshot
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/**
 * The Download Holidays flow (I102): the bridge result lands in the store
 * as a new generation, and failures surface as structured errors.
 */
class HolidayDownloadViewModelTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private val fixtureNames = listOf(
        "config.json",
        "leave_years/2026.json",
        "holiday_cache/federal_holidays_2026.json",
    )

    private fun resource(name: String): String =
        checkNotNull(javaClass.classLoader?.getResource(name)) { "missing resource $name" }
            .readText(Charsets.UTF_8)

    private fun publishedStore(): Pair<StoreCoordinator, String> {
        val coordinator = StoreCoordinator(tmp.newFolder())
        val candidate = StoreCandidate()
        for (name in fixtureNames) {
            candidate.put(name, resource(name))
        }
        val published = runBlocking { coordinator.publish(candidate, expectedBase = null, fingerprint = "holiday-test") }
        assertTrue("fixture rejected: $published", published is PublishResult.Published)
        return coordinator to (published as PublishResult.Published).generationId
    }

    private fun downloadResult(): MaintenanceResult = MaintenanceResult(
        files = mapOf(
            "holiday_cache/federal_holidays_2026.json" to """{"schema_version":1,"year":2026,"holidays":[{"name":"A"}]}""",
            "holiday_cache/federal_holidays_2027.json" to """{"schema_version":1,"year":2027,"holidays":[{"name":"B"},{"name":"C"}]}""",
        ),
        preview = JSONObject()
            .put("kind", "download_holidays")
            .put("years", org.json.JSONArray(listOf(2026, 2027)))
            .put("counts", JSONObject().put("2026", 1).put("2027", 2)),
    )

    private inner class FakeMaintenance : MaintenanceRead {
        var result: MaintenanceResult? = null
        var failure: CoreError? = null
        var receivedToday: java.time.LocalDate? = null

        override suspend fun downloadHolidays(
            snapshot: StorageSnapshot,
            today: java.time.LocalDate,
        ): MaintenanceResult {
            receivedToday = today
            failure?.let { throw it }
            return result ?: downloadResult()
        }

        override suspend fun leaveYearExport(snapshot: StorageSnapshot, year: Int): String = error("unused")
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
        override suspend fun carryoverStatus(
            year: Int?, store: com.westmouthbay.useorlose.core.StoreFiles, configJson: String?,
        ): com.westmouthbay.useorlose.core.CarryoverStatusResult = error("unused")
        override suspend fun acknowledgeCarryover(
            year: Int, store: com.westmouthbay.useorlose.core.StoreFiles, configJson: String?,
        ): MaintenanceResult = error("unused")
        override suspend fun reconcilePreview(
            year: Int, store: com.westmouthbay.useorlose.core.StoreFiles,
        ): com.westmouthbay.useorlose.core.ReconcilePreview = error("unused")
        override suspend fun forceBalance(
            year: Int, date: java.time.LocalDate, category: String, hours: Double, comment: String,
            store: com.westmouthbay.useorlose.core.StoreFiles,
        ): MaintenanceResult = error("unused")
        override suspend fun accrualChange(
            year: Int, category: String, effectiveDate: java.time.LocalDate, hours: Double, reason: String,
            store: com.westmouthbay.useorlose.core.StoreFiles,
        ): MaintenanceResult = error("unused")
        override suspend fun expirationExtend(
            year: Int, transactionId: String, newDate: java.time.LocalDate, reason: String,
            store: com.westmouthbay.useorlose.core.StoreFiles, configJson: String?,
        ): MaintenanceResult = error("unused")
        override suspend fun startingBalance(
            year: Int, category: String, hours: Double, reason: String, store: com.westmouthbay.useorlose.core.StoreFiles,
        ): MaintenanceResult = error("unused")
    }

    private fun viewModel(coordinator: StoreCoordinator, maintenance: MaintenanceRead): HolidayDownloadViewModel =
        HolidayDownloadViewModel(
            maintenance = maintenance,
            store = coordinator,
            timeSource = com.westmouthbay.useorlose.core.TimeSource.fixed("2026-06-15"),
            providedScope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
        )

    @Test
    fun downloadPublishesTheReturnedCacheFiles() = runBlocking {
        val (coordinator, baseId) = publishedStore()
        val maintenance = FakeMaintenance()
        val vm = viewModel(coordinator, maintenance)
        vm.download()
        vm.awaitIdle()

        val state = vm.state.value
        assertTrue(state.completed)
        assertEquals(null, state.error)
        // I116: the bridge is told today so it can resolve the current leave year.
        assertEquals(java.time.LocalDate.parse("2026-06-15"), maintenance.receivedToday)
        assertEquals(listOf(2026, 2027), state.years)
        assertEquals(mapOf(2026 to 1, 2027 to 2), state.counts)
        assertEquals(3, state.totalHolidays)
        val snapshot = (coordinator.open() as com.westmouthbay.useorlose.storage.OpenResult.Ready).snapshot
        assertTrue(snapshot.generationId != baseId)
        assertTrue("holiday_cache/federal_holidays_2027.json" in snapshot.files)
        assertEquals(
            """{"schema_version":1,"year":2027,"holidays":[{"name":"B"},{"name":"C"}]}""",
            snapshot.files["holiday_cache/federal_holidays_2027.json"],
        )
    }

    @Test
    fun bridgeFailureSurfacesAsError() = runBlocking {
        val (coordinator, _) = publishedStore()
        val maintenance = FakeMaintenance()
        maintenance.failure = CoreError.Read("HOLIDAY_DOWNLOAD_FAILED", "request", "No network.")
        val vm = viewModel(coordinator, maintenance)
        vm.download()
        vm.awaitIdle()

        val state = vm.state.value
        assertTrue(!state.completed)
        assertEquals("HOLIDAY_DOWNLOAD_FAILED", state.error?.code)
    }

    @Test
    fun unavailableStoreFailsBeforeTheBridge() = runBlocking {
        val coordinator = StoreCoordinator(tmp.newFolder())
        val vm = viewModel(coordinator, FakeMaintenance())
        vm.download()
        vm.awaitIdle()

        val state = vm.state.value
        assertTrue(!state.completed)
        assertEquals("STORE_UNAVAILABLE", state.error?.code)
    }
}
