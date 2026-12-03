package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.MaintenanceRead
import com.westmouthbay.useorlose.core.MaintenanceResult
import com.westmouthbay.useorlose.core.RestoreChange
import com.westmouthbay.useorlose.core.RestoreConfigProvenance
import com.westmouthbay.useorlose.core.RestoreStagedDefaults
import com.westmouthbay.useorlose.core.RestoreSummary
import com.westmouthbay.useorlose.core.RestoreWriteOrigin
import com.westmouthbay.useorlose.core.StoreFiles
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorageSnapshot
import com.westmouthbay.useorlose.ui.AppHostViewModel
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.security.MessageDigest
import java.time.LocalDate

/**
 * REST-05/06/07 JVM coverage for the SC3 restore contract: the immutable
 * reviewed plan, apply regeneration and verification, the single-use
 * completion with the defaults flag, and the host acknowledgment state.
 */
class RestoreViewModelTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private fun sha256(text: String): String =
        MessageDigest.getInstance("SHA-256").digest(text.toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it.toInt() and 0xFF) }

    private fun plan(
        mode: String,
        snapshot: StorageSnapshot?,
        archiveIdentity: String,
        files: Map<String, String>,
        defaultsStaged: Boolean = false,
    ): RestoreSummary {
        val writeOrigins = files.keys.associateWith { path ->
            if (defaultsStaged && path == "config.json") RestoreWriteOrigin.DEFAULTS_STAGED
            else RestoreWriteOrigin.ARCHIVE_VERBATIM
        }
        val defaultsSha256 = if (defaultsStaged) sha256(files.getValue("config.json")) else null
        return RestoreSummary(
            status = "ready",
            mode = mode,
            token = "token:$mode:${snapshot?.generationId}:$archiveIdentity",
            writesFingerprint = sha256(files.entries.sortedBy { it.key }.joinToString("") { (p, t) -> "$p\u0000${sha256(t)}\n" }),
            affectedYears = emptyList(),
            changes = files.keys.map { path -> RestoreChange(path, "add", null, null, null) },
            warnings = emptyList(),
            conflicts = emptyList(),
            files = files,
            archiveIdentity = archiveIdentity,
            currentIdentity = snapshot?.generationId ?: "empty",
            defaultZoneId = null,
            defaultsSha256 = defaultsSha256,
            configProvenance = if (defaultsStaged) RestoreConfigProvenance.DEFAULTS_STAGED else RestoreConfigProvenance.ARCHIVE,
            defaultsStaged = defaultsStaged,
            stagedDefaults = if (defaultsStaged) RestoreStagedDefaults(6.0, 4.0, "America/New_York") else null,
            writeHashes = files.mapValues { (_, text) -> sha256(text) },
            writeOrigins = writeOrigins,
        )
    }

    private inner class FakeMaintenance : MaintenanceRead {
        var preview: RestoreSummary? = null
        var apply: RestoreSummary? = null
        var previewCalls = 0
        var applyCalls = 0

        override suspend fun restorePreview(
            snapshot: StorageSnapshot?,
            archiveText: String,
            mode: String,
            archiveIdentity: String,
            defaultZoneId: String?,
        ): RestoreSummary {
            previewCalls++
            return (preview ?: plan(mode, snapshot, archiveIdentity, emptyMap())).copy(files = emptyMap())
        }

        override suspend fun restoreApply(
            snapshot: StorageSnapshot?,
            archiveText: String,
            mode: String,
            archiveIdentity: String,
            defaultZoneId: String?,
        ): RestoreSummary {
            applyCalls++
            return apply ?: preview ?: plan(mode, snapshot, archiveIdentity, emptyMap())
        }

        private fun plan(mode: String, snapshot: StorageSnapshot?, archiveIdentity: String, files: Map<String, String>) =
            this@RestoreViewModelTest.plan(mode, snapshot, archiveIdentity, files)

        override suspend fun leaveYearExport(snapshot: StorageSnapshot, year: Int): String = error("unused")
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
        override suspend fun setRules(store: StoreFiles, configJson: String, rules: Map<String, Map<String, Any>>): MaintenanceResult =
            error("unused")
        override suspend fun expirationExtend(
            year: Int, transactionId: String, newDate: LocalDate, reason: String, store: StoreFiles, configJson: String?,
        ): MaintenanceResult = error("unused")
        override suspend fun startingBalance(year: Int, category: String, hours: Double, reason: String, store: StoreFiles): MaintenanceResult =
            error("unused")
    }

    private fun viewModel(coordinator: StoreCoordinator, maintenance: MaintenanceRead): RestoreViewModel =
        RestoreViewModel(maintenance, coordinator, CoroutineScope(Dispatchers.Unconfined + SupervisorJob()))

    private fun validLedger(): String {
        val startDate = LocalDate.parse("2026-01-11")
        val periods = JSONArray()
        var current = startDate
        for (number in 1..26) {
            val end = current.plusDays(13)
            periods.put(
                JSONObject()
                    .put("pay_period_number", number)
                    .put("start_date", current.toString())
                    .put("end_date", end.toString())
                    .put("pay_date", end.plusDays(6).toString())
                    .put("accrual_date", end.toString()),
            )
            current = end.plusDays(1)
        }
        return JSONObject()
            .put("schema_version", 1)
            .put("leave_year", 2026)
            .put("leave_year_start", startDate.toString())
            .put("leave_year_end", current.minusDays(1).toString())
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
        candidate.put("leave_years/2026.json", validLedger())
        assertTrue(runBlocking { coordinator.publish(candidate, null, "base") } is PublishResult.Published)
        return coordinator
    }

    private fun stagedConfig(): String =
        """{"schema_version": 1, "defaults": {"annual_leave_accrual_hours": 6.0, "sick_leave_accrual_hours": 4.0}}"""

    @Test
    fun defaultsStagedEmptyApplyCompletesOnceWithDefaultsAdded() = runBlocking {
        val root = tmp.newFolder("empty")
        val coordinator = StoreCoordinator(root)
        val files = mapOf("config.json" to stagedConfig(), "leave_years/2026.json" to validLedger())
        val maintenance = FakeMaintenance().apply {
            preview = plan("merge", null, "archive-bytes", files, defaultsStaged = true)
            apply = plan("merge", null, "archive-bytes", files, defaultsStaged = true)
        }
        val vm = viewModel(coordinator, maintenance)
        vm.begin(RestoreArchive("backup.json", "{}", "archive-bytes"))
        vm.awaitIdle()

        val review = checkNotNull(vm.state.value.review)
        assertTrue(review.summary.defaultsStaged)
        assertNull(review.generationId)
        assertEquals(RestoreConfigProvenance.DEFAULTS_STAGED, review.summary.configProvenance)

        vm.apply()
        vm.awaitIdle()
        val completion = checkNotNull(vm.state.value.completion)
        assertEquals(2, completion.changedFiles)
        assertTrue(completion.defaultsAdded)

        // Single use, request bound.
        assertEquals(completion, vm.consumeCompletion(completion.requestId))
        assertNull(vm.consumeCompletion(completion.requestId))
        assertNull(vm.consumeCompletion(completion.requestId + 1))
    }

    @Test
    fun ordinaryReadyApplyCompletesWithoutDefaultsAdded() = runBlocking {
        val root = tmp.newFolder("ready")
        val coordinator = seededStore(root)
        val files = mapOf("config.json" to stagedConfig())
        val maintenance = FakeMaintenance().apply {
            preview = plan("merge", (coordinator.open() as OpenResult.Ready).snapshot, "archive-bytes", files)
            apply = plan("merge", (coordinator.open() as OpenResult.Ready).snapshot, "archive-bytes", files)
        }
        val vm = viewModel(coordinator, maintenance)
        vm.begin(RestoreArchive("backup.json", "{}", "archive-bytes"))
        vm.awaitIdle()
        vm.apply()
        vm.awaitIdle()
        val completion = checkNotNull(vm.state.value.completion)
        assertEquals(1, completion.changedFiles)
        assertFalse(completion.defaultsAdded)
    }

    @Test
    fun staleGenerationRequiresFreshReviewAndPublishesNothing() = runBlocking {
        val root = tmp.newFolder("stale")
        val coordinator = seededStore(root)
        val base = (coordinator.open() as OpenResult.Ready).snapshot
        val files = mapOf("config.json" to stagedConfig())
        val maintenance = FakeMaintenance().apply {
            preview = plan("merge", base, "archive-bytes", files)
            apply = plan("merge", base, "archive-bytes", files)
        }
        val vm = viewModel(coordinator, maintenance)
        vm.begin(RestoreArchive("backup.json", "{}", "archive-bytes"))
        vm.awaitIdle()

        // A newer generation appears after the review.
        val changed = StoreCandidate(base.files).put("config.json", "{\"schema_version\":1,\"defaults\":{},\"new\":true}")
        assertTrue(coordinator.publish(changed, base.generationId, "other") is PublishResult.Published)

        vm.apply()
        vm.awaitIdle()
        assertTrue(vm.state.value.stale)
        assertNull(vm.state.value.completion)
        assertEquals(0, maintenance.applyCalls)
        // The intervening generation is untouched: no restore write happened.
        assertEquals(
            "{\"schema_version\":1,\"defaults\":{},\"new\":true}",
            (coordinator.open() as OpenResult.Ready).snapshot.files.getValue("config.json"),
        )
    }

    @Test
    fun changedApplyPlanInvalidatesTheReviewWithoutPublishing() = runBlocking {
        val root = tmp.newFolder("changed-plan")
        val coordinator = seededStore(root)
        val base = (coordinator.open() as OpenResult.Ready).snapshot
        val files = mapOf("config.json" to stagedConfig())
        val maintenance = FakeMaintenance().apply {
            preview = plan("merge", base, "archive-bytes", files)
            apply = plan("merge", base, "archive-bytes", mapOf("config.json" to "{\"schema_version\":1,\"defaults\":{},\"tampered\":true}"))
        }
        val vm = viewModel(coordinator, maintenance)
        vm.begin(RestoreArchive("backup.json", "{}", "archive-bytes"))
        vm.awaitIdle()
        vm.apply()
        vm.awaitIdle()

        assertTrue(vm.state.value.stale)
        assertNull(vm.state.value.completion)
        assertEquals(base.files.getValue("config.json"), (coordinator.open() as OpenResult.Ready).snapshot.files.getValue("config.json"))
    }

    @Test
    fun noopReadyCompletesWithoutPublication() = runBlocking {
        val root = tmp.newFolder("noop")
        val coordinator = seededStore(root)
        val base = (coordinator.open() as OpenResult.Ready).snapshot
        val maintenance = FakeMaintenance().apply {
            preview = plan("merge", base, "archive-bytes", emptyMap())
            apply = plan("merge", base, "archive-bytes", emptyMap())
        }
        val vm = viewModel(coordinator, maintenance)
        vm.begin(RestoreArchive("backup.json", "{}", "archive-bytes"))
        vm.awaitIdle()
        vm.apply()
        vm.awaitIdle()

        val completion = checkNotNull(vm.state.value.completion)
        assertEquals(0, completion.changedFiles)
        assertFalse(completion.defaultsAdded)
        assertEquals(base.generationId, (coordinator.open() as OpenResult.Ready).snapshot.generationId)
    }

    @Test
    fun blockedPlanNeverPublishes() = runBlocking {
        val root = tmp.newFolder("blocked")
        val coordinator = seededStore(root)
        val base = (coordinator.open() as OpenResult.Ready).snapshot
        val blocked = plan("merge", base, "archive-bytes", emptyMap()).copy(
            status = "blocked",
            conflicts = listOf(com.westmouthbay.useorlose.core.RestoreConflict("DESTINATION_EXISTS", "Blocked", null, null, null, null)),
        )
        val maintenance = FakeMaintenance().apply {
            preview = blocked.copy(files = emptyMap())
        }
        val vm = viewModel(coordinator, maintenance)
        vm.begin(RestoreArchive("backup.json", "{}", "archive-bytes"))
        vm.awaitIdle()
        vm.apply()
        vm.awaitIdle()

        assertNull(vm.state.value.completion)
        assertEquals(0, maintenance.applyCalls)
        assertEquals(base.generationId, (coordinator.open() as OpenResult.Ready).snapshot.generationId)
    }

    @Test
    fun hostAcknowledgmentFlagStartsIdleAndDismissesOnce() {
        val host = AppHostViewModel()
        assertFalse(host.showRestoreDefaultsAcknowledgment.value)
        host.showRestoreDefaultsAcknowledgment()
        assertTrue(host.showRestoreDefaultsAcknowledgment.value)
        host.dismissRestoreDefaultsAcknowledgment()
        assertFalse(host.showRestoreDefaultsAcknowledgment.value)
    }
}
