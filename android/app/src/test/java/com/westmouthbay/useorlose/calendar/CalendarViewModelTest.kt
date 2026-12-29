package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.CarryoverCreateRequest
import com.westmouthbay.useorlose.core.CarryoverCreationResult
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.CoreRead
import com.westmouthbay.useorlose.core.CreationRead
import com.westmouthbay.useorlose.core.CreationResult
import com.westmouthbay.useorlose.core.DatedBalanceRequest
import com.westmouthbay.useorlose.core.DatedBalanceResult
import com.westmouthbay.useorlose.core.DateRequest
import com.westmouthbay.useorlose.core.DayActivityResult
import com.westmouthbay.useorlose.core.MaintenanceResult
import com.westmouthbay.useorlose.core.ManualCreateRequest
import com.westmouthbay.useorlose.core.MonthViewRequest
import com.westmouthbay.useorlose.core.MonthViewResult
import com.westmouthbay.useorlose.core.PayPeriodDetailResult
import com.westmouthbay.useorlose.core.PeriodInfo
import com.westmouthbay.useorlose.core.ReconcilePreview
import com.westmouthbay.useorlose.core.ReconcileYear
import com.westmouthbay.useorlose.core.RestoreSummary
import com.westmouthbay.useorlose.core.SetupDefaultsRequest
import com.westmouthbay.useorlose.core.SetupDefaultsResult
import com.westmouthbay.useorlose.core.StoreFiles
import com.westmouthbay.useorlose.core.TimeSource
import com.westmouthbay.useorlose.core.TodayCreateRequest
import com.westmouthbay.useorlose.core.TodayTicker
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.DiskStoreIo
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.StorageSnapshot
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StoreDigest
import com.westmouthbay.useorlose.storage.StoreIo
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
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
import java.io.IOException
import java.nio.file.Files
import java.time.LocalDate
import java.time.YearMonth

/**
 * State-machine tests against the pinned Calendar 2026 fixture (real store
 * metadata: year bounds, 26 periods) with a deterministic fake bridge that
 * returns the reference values from the acceptance table.
 */
class CalendarViewModelTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private val jan13 = LocalDate.parse("2026-01-13")
    private val jan16 = LocalDate.parse("2026-01-16")
    private val jan22 = LocalDate.parse("2026-01-22")
    private val jan24 = LocalDate.parse("2026-01-24")
    private val jan25 = LocalDate.parse("2026-01-25")
    private val feb7 = LocalDate.parse("2026-02-07")
    private val jan4_2027 = LocalDate.parse("2027-01-04")
    private val jan9_2027 = LocalDate.parse("2027-01-09")

    private val fixtureNames = listOf(
        "config.json",
        "leave_years/2026.json",
        "holiday_cache/federal_holidays_2026.json",
    )

    // ---- harness ---------------------------------------------------------

    private fun resource(name: String): String =
        checkNotNull(javaClass.classLoader?.getResource(name)) { "missing resource $name" }
            .readText(Charsets.UTF_8)

    private fun publishedStore(): Pair<File, StoreCoordinator> {
        val root = tmp.newFolder()
        val coordinator = StoreCoordinator(root)
        val candidate = StoreCandidate()
        for (name in fixtureNames) {
            candidate.put(name, resource(name))
        }
        val published = runBlocking { coordinator.publish(candidate, expectedBase = null, fingerprint = "vm-test") }
        assertTrue("fixture rejected: $published", published is PublishResult.Published)
        return root to coordinator
    }

    private fun storeTree(root: File): Map<String, String> =
        Files.walk(root.toPath())
            .filter { Files.isRegularFile(it) }
            .toList()
            .associate { it.toString() to it.toFile().readText(Charsets.UTF_8) }

    private fun viewModel(
        coordinator: StoreCoordinator,
        bridge: FakeBridge,
        creation: FakeCreationBridge = FakeCreationBridge(),
    ): CalendarViewModel =
        CalendarViewModel(
            maintenance = FakeMaintenance(),
            bridge = bridge,
            creation = creation,
            store = coordinator,
            timeSource = TimeSource.fixed("2026-01-16"),
            displaySettings = CalendarDisplaySettings(),
            providedScope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
        )

    @Test
    fun freshStoreProposalPrefillsTheSharedStandardSchedule() = runBlocking {
        val root = tmp.newFolder("fresh")
        val creation = FakeCreationBridge().apply {
            setupDefaultsResult = SetupDefaultsResult(
                leaveYearStart = LocalDate.parse("2026-01-11"),
                payPeriodCount = 26,
                annualAccrual = 6.0,
                sickAccrual = 4.0,
            )
        }
        val vm = viewModel(StoreCoordinator(root), standardBridge(), creation)
        vm.onLaunch()
        vm.awaitIdle()

        val proposal = vm.setupProposalFor(jan16)
        assertEquals(2026, proposal.year)
        assertEquals("2026-01-11", proposal.leaveYearStart)
        assertEquals(26, proposal.payPeriods)
        // Lossless plain decimal text (I277): no formatter rounding.
        assertEquals("6", proposal.annualAccrual)
        assertEquals("4", proposal.sickAccrual)
        assertTrue(proposal.opmDefaults)
        // The request carries the fresh-store metadata selection only.
        assertEquals(2026, creation.lastRequest?.year)
        assertNull(creation.lastRequest?.successorStart)
        assertNull(creation.lastRequest?.configJson)
    }

    @Test
    fun successorProposalResumesTheStoredScheduleWithoutOpmDefaults() = runBlocking {
        val (_, store) = publishedStore()
        val creation = FakeCreationBridge().apply {
            setupDefaultsResult = SetupDefaultsResult(
                leaveYearStart = LocalDate.parse("2027-01-10"),
                payPeriodCount = 26,
                annualAccrual = 6.0,
                sickAccrual = 4.0,
            )
        }
        val vm = viewModel(store, standardBridge(), creation)
        vm.onLaunch()
        vm.awaitIdle()

        val proposal = vm.setupProposalFor(jan4_2027)
        assertEquals(2027, proposal.year)
        assertEquals("2027-01-10", proposal.leaveYearStart)
        assertEquals(26, proposal.payPeriods)
        assertEquals("6", proposal.annualAccrual)
        assertEquals("4", proposal.sickAccrual)
        assertFalse(proposal.opmDefaults)
        // The successor date and the saved config ride along for the shared
        // defaults projection.
        assertEquals(LocalDate.parse("2027-01-10"), creation.lastRequest?.successorStart)
        assertNotNull(creation.lastRequest?.configJson)
    }

    @Test
    fun proposalFormatsTheSharedAccrualDefaults() = runBlocking {
        val root = tmp.newFolder("fresh")
        val creation = FakeCreationBridge().apply {
            setupDefaultsResult = SetupDefaultsResult(
                leaveYearStart = LocalDate.parse("2026-01-11"),
                payPeriodCount = 26,
                annualAccrual = 1.25,
                sickAccrual = 3.5,
            )
        }
        val vm = viewModel(StoreCoordinator(root), standardBridge(), creation)
        vm.onLaunch()
        vm.awaitIdle()

        val proposal = vm.setupProposalFor(jan16)
        assertEquals("1.25", proposal.annualAccrual)
        assertEquals("3.5", proposal.sickAccrual)
    }

    @Test
    fun proposalKeepsASavedNonPresetAtFullPrecision() = runBlocking {
        val root = tmp.newFolder("fresh")
        val creation = FakeCreationBridge().apply {
            setupDefaultsResult = SetupDefaultsResult(
                leaveYearStart = LocalDate.parse("2026-01-11"),
                payPeriodCount = 26,
                annualAccrual = 5.9999,
                sickAccrual = 4.0,
            )
        }
        val vm = viewModel(StoreCoordinator(root), standardBridge(), creation)
        vm.onLaunch()
        vm.awaitIdle()

        // The old formatter rounded 5.9999 into "6.00"; the proposal now
        // carries the lossless value so it can never select the six preset.
        val proposal = vm.setupProposalFor(jan16)
        assertEquals("5.9999", proposal.annualAccrual)
        assertEquals("4", proposal.sickAccrual)
    }

    @Test
    fun unavailableDefaultsLeaveTheFormUnfilledInsteadOfInventingThem() = runBlocking {
        val root = tmp.newFolder("fresh")
        // The creation bridge returns null: nothing is substituted.
        val vm = viewModel(StoreCoordinator(root), standardBridge(), FakeCreationBridge())
        vm.onLaunch()
        vm.awaitIdle()

        val proposal = vm.setupProposalFor(jan16)
        assertEquals(2026, proposal.year)
        assertEquals("", proposal.leaveYearStart)
        assertNull(proposal.payPeriods)
        assertEquals("", proposal.annualAccrual)
        assertEquals("", proposal.sickAccrual)
        assertFalse(proposal.opmDefaults)
    }

    @Test
    fun successorProposalKeepsTheMetadataDateWhenTheBridgeIsUnavailable() = runBlocking {
        val (_, store) = publishedStore()
        val vm = viewModel(store, standardBridge(), FakeCreationBridge())
        vm.onLaunch()
        vm.awaitIdle()

        // The successor date is stored metadata, not an invented default;
        // the count and rates stay unfilled for manual entry.
        val proposal = vm.setupProposalFor(jan4_2027)
        assertEquals("2027-01-10", proposal.leaveYearStart)
        assertNull(proposal.payPeriods)
        assertEquals("", proposal.annualAccrual)
        assertEquals("", proposal.sickAccrual)
        assertFalse(proposal.opmDefaults)
    }

    @Test
    fun recoverableStartupSkipsWelcomeAndOpensTheChosenGeneration() = runBlocking {
        val (root, store) = publishedStore()
        File(root, "active.json").writeText("{")
        val recoveryTree = storeTree(root)
        val vm = viewModel(store, standardBridge())

        vm.onLaunch()
        vm.awaitIdle()

        val state = vm.state.value
        assertFalse(state.storeOpening)
        assertFalse(state.setupRequired)
        assertNull(state.today)
        val choice = checkNotNull(state.recovery).choices.single()
        assertEquals(listOf(2026), choice.years)
        assertEquals(recoveryTree, storeTree(root))

        vm.recoverStore(choice.generationId)
        vm.awaitIdle()

        assertNull(vm.state.value.recovery)
        assertTrue(vm.state.value.openedAfterRecovery)
        assertEquals(jan16, vm.state.value.balanceDate)
        assertEquals(90.0, checkNotNull(vm.state.value.balance).balances.getValue("annual"), 0.001)
        assertEquals(
            recoveryTree.filterKeys { !it.endsWith("active.json") },
            storeTree(root).filterKeys { !it.endsWith("active.json") },
        )
    }

    @Test
    fun forceBalanceRequiresASecondReviewWhenTheLedgerChanges() = runBlocking {
        val (root, store) = publishedStore()
        val first = (store.open() as com.westmouthbay.useorlose.storage.OpenResult.Ready).snapshot
        val path = "leave_years/2026.json"
        val maintenance = object : FakeMaintenance() {
            override suspend fun forceBalance(
                year: Int,
                date: LocalDate,
                category: String,
                hours: Double,
                comment: String,
                store: StoreFiles,
            ): MaintenanceResult {
                val ledger = JSONObject(store.files.getValue(path))
                val current = if (ledger.toString().contains("intervening-entry")) 88.0 else 90.0
                val delta = hours - current
                ledger.put("synthetic_reviewed_adjustment", delta)
                return MaintenanceResult(mapOf(path to ledger.toString()), JSONObject().put("adjustment", delta))
            }
        }
        val vm = MaintenanceViewModel(
            maintenance = maintenance,
            bridge = standardBridge(),
            store = store,
            providedScope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
        )
        vm.beginForceBalance(2026)
        vm.onDateChanged(jan16.toString())
        vm.onCategoryChanged("annual")
        vm.onHoursChanged("80")
        vm.onReasonChanged("Synthetic reviewed target")
        vm.submit()
        vm.awaitIdle()
        assertEquals(-10.0, checkNotNull(vm.state.value.preview).preview.getDouble("adjustment"), 0.0)

        val concurrentLedger = JSONObject(first.files.getValue(path))
        concurrentLedger.getJSONArray("transactions").put(
            JSONObject().put("id", "intervening-entry").put("date", jan16.toString())
                .put("category", "annual").put("direction", "used").put("hours", 2.0),
        )
        val concurrent = StoreCandidate(first.files).put(path, concurrentLedger.toString())
        val second = store.publish(concurrent, first.generationId, "concurrent") as PublishResult.Published
        val before = storeTree(root)

        vm.applyReviewed()
        vm.awaitIdle()
        assertFalse(vm.state.value.published)
        assertTrue(vm.state.value.stale)
        assertEquals(second.generationId, vm.state.value.previewedBase)
        assertEquals(-8.0, checkNotNull(vm.state.value.preview).preview.getDouble("adjustment"), 0.0)
        assertEquals(before, storeTree(root))

        vm.applyReviewed()
        vm.awaitIdle()
        assertTrue(vm.state.value.published)
        val after = (store.open() as com.westmouthbay.useorlose.storage.OpenResult.Ready).snapshot
        val applied = after.files.getValue(path)
        assertTrue(applied.contains("intervening-entry"))
        assertEquals(-8.0, JSONObject(applied).getDouble("synthetic_reviewed_adjustment"), 0.0)
    }

    @Test
    fun reconciliationRefreshesForEitherStoreRaceAndPublishesTheReviewedSuccessorsOnce() = runBlocking {
        val (root, store) = publishedStore()
        val source = (store.open() as OpenResult.Ready).snapshot
        val sourcePath = "leave_years/2026.json"
        val cachePath = "holiday_cache/federal_holidays_2026.json"
        val successors = StoreCandidate(source.files)
        for (year in 2027..2028) {
            successors.put(
                "leave_years/$year.json",
                JSONObject(source.files.getValue(sourcePath))
                    .put("leave_year", year)
                    .put("fixture_state", "before")
                    .toString(),
            )
        }
        val first = store.publish(successors, source.generationId, "seed-successors") as PublishResult.Published
        val entered = CompletableDeferred<Unit>()
        val resume = CompletableDeferred<Unit>()
        var holdConfirm = false
        val maintenance = object : FakeMaintenance() {
            override suspend fun reconcilePreview(year: Int, store: StoreFiles): ReconcilePreview {
                if (holdConfirm) {
                    holdConfirm = false
                    entered.complete(Unit)
                    resume.await()
                }
                val changes = (year..2028).mapNotNull { successor ->
                    val path = "leave_years/$successor.json"
                    val ledger = JSONObject(store.files.getValue(path))
                    if (ledger.getString("fixture_state") == "after") null
                    else successor to ledger.put("fixture_state", "after").toString()
                }
                return ReconcilePreview(
                    affectedYears = changes.map { it.first },
                    years = changes.map { (successor, _) ->
                        ReconcileYear(
                            successor, mapOf("annual" to 240.0), mapOf("annual" to 230.0),
                            emptyList(), emptyList(), emptySet(), emptyList(),
                        )
                    },
                    previewFingerprint = "unchanged-accounting-token",
                    files = changes.associate { (successor, ledger) -> "leave_years/$successor.json" to ledger },
                )
            }
        }
        val vm = MaintenanceViewModel(maintenance, standardBridge(), store, CoroutineScope(Dispatchers.Unconfined + SupervisorJob()))
        vm.previewReconcile(2027)
        vm.awaitIdle()
        assertEquals(first.generationId, vm.state.value.reconcileReview?.generationId)
        assertEquals(listOf(2027, 2028), vm.state.value.reconcileReview?.plan?.affectedYears)

        val original = (store.open() as OpenResult.Ready).snapshot
        val cacheA = original.files.getValue(cachePath) + "\n"
        val second = store.publish(StoreCandidate(original.files).put(cachePath, cacheA), first.generationId, "cache-a")
            as PublishResult.Published
        val afterFirstRace = storeTree(root)
        vm.applyReconcile()
        vm.awaitIdle()
        assertTrue(vm.state.value.stale)
        assertEquals(second.generationId, vm.state.value.reconcileReview?.generationId)
        assertEquals(afterFirstRace, storeTree(root))

        holdConfirm = true
        vm.applyReconcile()
        withTimeout(5_000) { entered.await() }
        val concurrent = (store.open() as OpenResult.Ready).snapshot
        val cacheB = cacheA + "\n"
        val third = store.publish(StoreCandidate(concurrent.files).put(cachePath, cacheB), second.generationId, "cache-b")
            as PublishResult.Published
        val afterSecondRace = storeTree(root)
        resume.complete(Unit)
        vm.awaitIdle()
        assertTrue(vm.state.value.stale)
        assertEquals(third.generationId, vm.state.value.reconcileReview?.generationId)
        assertEquals(afterSecondRace, storeTree(root))

        vm.applyReconcile()
        vm.awaitIdle()
        assertTrue(vm.state.value.published)
        val applied = (store.open() as OpenResult.Ready).snapshot
        assertEquals(source.files.getValue(sourcePath), applied.files.getValue(sourcePath))
        assertEquals(cacheB, applied.files.getValue(cachePath))
        for (year in 2027..2028) {
            val ledger = JSONObject(applied.files.getValue("leave_years/$year.json"))
            assertEquals("after", ledger.getString("fixture_state"))
        }

        val publishedTree = storeTree(root)
        vm.previewReconcile(2027)
        vm.awaitIdle()
        assertEquals(emptyList<Int>(), vm.state.value.reconcileReview?.plan?.affectedYears)
        vm.applyReconcile()
        vm.awaitIdle()
        assertFalse(vm.state.value.published)
        assertEquals(publishedTree, storeTree(root))
    }

    @Test
    fun restoreCanReviewAndActivateAnEmptyStoreAndBlocksRecovery() = runBlocking {
        val root = tmp.newFolder("restore-empty")
        val store = StoreCoordinator(root)
        val files = fixtureNames.associateWith(::resource)
        val maintenance = object : FakeMaintenance() {
            override suspend fun restorePreview(
                snapshot: StorageSnapshot?, archiveText: String, mode: String, archiveIdentity: String,
                defaultZoneId: String?,
            basisResolutions: Map<Int, String>,
            ): RestoreSummary {
                assertNull(snapshot)
                assertEquals("archive-bytes", archiveIdentity)
                return restorePlan(snapshot, mode, archiveIdentity, files).copy(files = emptyMap())
            }

            override suspend fun restoreApply(
                snapshot: StorageSnapshot?, archiveText: String, mode: String, archiveIdentity: String,
                defaultZoneId: String?,
            basisResolutions: Map<Int, String>,
            ): RestoreSummary = restorePlan(snapshot, mode, archiveIdentity, files)
        }
        val vm = RestoreViewModel(maintenance, store, CoroutineScope(Dispatchers.Unconfined + SupervisorJob()))
        val archive = RestoreArchive("backup.json", "{}", "archive-bytes")
        vm.begin(archive)
        vm.awaitIdle()
        assertNull(checkNotNull(vm.state.value.review).generationId)
        assertTrue(store.open() is OpenResult.Empty)

        vm.apply()
        vm.awaitIdle()
        val completion = checkNotNull(vm.state.value.completion)
        assertEquals(files.size, completion.changedFiles)
        assertEquals(files, completion.snapshot.files)
        assertEquals(completion.snapshot.generationId, (store.open() as OpenResult.Ready).snapshot.generationId)
        val committed = storeTree(root)
        vm.apply()
        vm.awaitIdle()
        assertEquals(committed, storeTree(root))

        File(root, "active.json").writeText("{")
        val damaged = storeTree(root)
        vm.begin(archive)
        vm.awaitIdle()
        assertEquals("RECOVERY_REQUIRED", vm.state.value.error?.code)
        assertNull(vm.state.value.review)
        assertEquals(damaged, storeTree(root))
    }

    @Test
    fun restoreRequiresAnotherReviewAfterAStoreRaceOrChangedWrites() = runBlocking {
        val (root, store) = publishedStore()
        val cachePath = "holiday_cache/federal_holidays_2026.json"
        val enteredApply = CompletableDeferred<Unit>()
        val resumeApply = CompletableDeferred<Unit>()
        var holdApply = false
        var plannedConfig = """{"schema_version":1,"restore_choice":"reviewed"}"""
        val maintenance = object : FakeMaintenance() {
            override suspend fun restorePreview(
                snapshot: StorageSnapshot?, archiveText: String, mode: String, archiveIdentity: String,
                defaultZoneId: String?,
            basisResolutions: Map<Int, String>,
            ): RestoreSummary = restorePlan(snapshot, mode, archiveIdentity, mapOf("config.json" to plannedConfig))
                .copy(files = emptyMap())

            override suspend fun restoreApply(
                snapshot: StorageSnapshot?, archiveText: String, mode: String, archiveIdentity: String,
                defaultZoneId: String?,
            basisResolutions: Map<Int, String>,
            ): RestoreSummary {
                if (holdApply) {
                    holdApply = false
                    enteredApply.complete(Unit)
                    resumeApply.await()
                }
                return restorePlan(snapshot, mode, archiveIdentity, mapOf("config.json" to plannedConfig))
            }
        }
        val vm = RestoreViewModel(maintenance, store, CoroutineScope(Dispatchers.Unconfined + SupervisorJob()))
        vm.begin(RestoreArchive("backup.json", "{}", "archive-bytes"))
        vm.awaitIdle()
        vm.switchMode("replace")
        vm.awaitIdle()
        assertEquals("replace", vm.state.value.review?.summary?.mode)

        val original = (store.open() as OpenResult.Ready).snapshot
        val changedCache = original.files.getValue(cachePath) + "\n"
        holdApply = true
        vm.apply()
        withTimeout(5_000) { enteredApply.await() }
        val candidate = StoreCandidate(original.files).put(cachePath, changedCache)
        val concurrent = store.publish(candidate, original.generationId, "cache-edit") as PublishResult.Published
        val before = storeTree(root)
        resumeApply.complete(Unit)
        vm.awaitIdle()
        assertTrue(vm.state.value.stale)
        assertEquals(concurrent.generationId, vm.state.value.review?.generationId)
        assertEquals(before, storeTree(root))

        val prior = checkNotNull(vm.state.value.review).summary
        plannedConfig = """{"schema_version":1,"restore_choice":"recomputed"}"""
        vm.apply()
        vm.awaitIdle()
        assertEquals(prior.token, vm.state.value.review?.summary?.token)
        assertTrue(prior.writesFingerprint != vm.state.value.review?.summary?.writesFingerprint)
        assertNull(vm.state.value.completion)
        assertEquals(before, storeTree(root))

        vm.apply()
        vm.awaitIdle()
        val committed = checkNotNull(vm.state.value.completion)
        assertEquals(1, committed.changedFiles)
        assertEquals(plannedConfig, committed.snapshot.files["config.json"])
        assertEquals(changedCache, committed.snapshot.files[cachePath])
    }

    @Test
    fun restoreRetryAcrossEitherSideOfPointerPublicationKeepsACompleteStore() = runBlocking {
        val restoredConfig = """{"schema_version":1,"restored":true}"""
        val writes = mapOf("config.json" to restoredConfig)
        val maintenance = object : FakeMaintenance() {
            override suspend fun restorePreview(
                snapshot: StorageSnapshot?, archiveText: String, mode: String, archiveIdentity: String,
                defaultZoneId: String?,
            basisResolutions: Map<Int, String>,
            ): RestoreSummary = restorePlan(snapshot, mode, archiveIdentity, writes).copy(files = emptyMap())

            override suspend fun restoreApply(
                snapshot: StorageSnapshot?, archiveText: String, mode: String, archiveIdentity: String,
                defaultZoneId: String?,
            basisResolutions: Map<Int, String>,
            ): RestoreSummary = restorePlan(snapshot, mode, archiveIdentity, writes)
        }
        for (afterPointer in listOf(false, true)) {
            val (root, initial) = publishedStore()
            val original = (initial.open() as OpenResult.Ready).snapshot
            val disk = DiskStoreIo()
            var injected = false
            val faulty = object : StoreIo by disk {
                override fun move(source: File, target: File) {
                    if (target.name != StorePaths.POINTER || injected) {
                        disk.move(source, target)
                        return
                    }
                    injected = true
                    if (afterPointer) disk.move(source, target)
                    throw IOException("Injected interruption")
                }
            }
            val coordinator = StoreCoordinator(root, io = faulty)
            val vm = RestoreViewModel(maintenance, coordinator, CoroutineScope(Dispatchers.Unconfined + SupervisorJob()))
            vm.begin(RestoreArchive("backup.json", "{}", "archive-bytes"))
            vm.awaitIdle()
            vm.apply()
            vm.awaitIdle()
            if (afterPointer) {
                // The pointer switched before the failure surfaced: the SC3
                // verification seam counts the durable commit as success.
                assertEquals(null, vm.state.value.error?.code)
                assertEquals(1, vm.state.value.completion?.changedFiles)
            } else {
                assertEquals("RESTORE_FAILED", vm.state.value.error?.code)
            }
            val restarted = (StoreCoordinator(root).open() as OpenResult.Ready).snapshot

            if (afterPointer) {
                assertEquals(original.files + writes, restarted.files)
            } else {
                assertEquals(original, restarted)
                vm.apply()
                vm.awaitIdle()
                assertEquals(1, vm.state.value.completion?.changedFiles)
            }
            val active = (coordinator.open() as OpenResult.Ready).snapshot
            assertEquals(original.files + writes, active.files)
        }
    }

    private fun restorePlan(
        snapshot: StorageSnapshot?, mode: String, archiveIdentity: String, files: Map<String, String>,
    ) = RestoreSummary(
        status = "ready",
        mode = mode,
        token = "$mode:${snapshot?.generationId}:$archiveIdentity",
        writesFingerprint = StoreDigest.treeOfStrings(files),
        affectedYears = emptyList(),
        changes = emptyList(),
        warnings = emptyList(),
        conflicts = emptyList(),
        files = files,
        archiveIdentity = archiveIdentity,
        currentIdentity = snapshot?.generationId ?: "empty",
        defaultZoneId = null,
        defaultsSha256 = null,
        configProvenance = null,
        defaultsStaged = false,
        stagedDefaults = null,
        writeHashes = files.mapValues { (_, value) ->
            java.security.MessageDigest.getInstance("SHA-256").digest(value.toByteArray(Charsets.UTF_8))
                .joinToString("") { "%02x".format(it.toInt() and 0xFF) }
        },
        writeOrigins = files.keys.associateWith { com.westmouthbay.useorlose.core.RestoreWriteOrigin.ARCHIVE_VERBATIM },
    )

    private open class FakeMaintenance : com.westmouthbay.useorlose.core.MaintenanceRead {
        override suspend fun leaveYearExport(snapshot: StorageSnapshot, year: Int): String = error("unused")

        override suspend fun repairPreview(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
        ): com.westmouthbay.useorlose.core.MaintenanceResult =
            com.westmouthbay.useorlose.core.MaintenanceResult(emptyMap(), org.json.JSONObject().put("changes", org.json.JSONArray()))

        override suspend fun repairApply(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
        ): com.westmouthbay.useorlose.core.MaintenanceResult =
            com.westmouthbay.useorlose.core.MaintenanceResult(emptyMap(), org.json.JSONObject().put("changes", org.json.JSONArray()))

        override suspend fun restorePreview(
            snapshot: StorageSnapshot?,
            archiveText: String,
            mode: String,
            archiveIdentity: String,
            defaultZoneId: String?,
            basisResolutions: Map<Int, String>,
        ): com.westmouthbay.useorlose.core.RestoreSummary = com.westmouthbay.useorlose.core.RestoreSummary(
            status = "ready", mode = mode, token = "t", writesFingerprint = "w", affectedYears = emptyList(),
            changes = emptyList(), warnings = emptyList(), conflicts = emptyList(), files = emptyMap(),
            archiveIdentity = archiveIdentity, currentIdentity = snapshot?.generationId ?: "empty",
            defaultZoneId = defaultZoneId, defaultsSha256 = null, configProvenance = null,
            defaultsStaged = false, stagedDefaults = null, writeHashes = emptyMap(), writeOrigins = emptyMap(),
        )

        override suspend fun restoreApply(
            snapshot: StorageSnapshot?,
            archiveText: String,
            mode: String,
            archiveIdentity: String,
            defaultZoneId: String?,
            basisResolutions: Map<Int, String>,
        ): com.westmouthbay.useorlose.core.RestoreSummary = com.westmouthbay.useorlose.core.RestoreSummary(
            status = "ready", mode = mode, token = "t", writesFingerprint = "w", affectedYears = emptyList(),
            changes = emptyList(), warnings = emptyList(), conflicts = emptyList(), files = emptyMap(),
            archiveIdentity = archiveIdentity, currentIdentity = snapshot?.generationId ?: "empty",
            defaultZoneId = defaultZoneId, defaultsSha256 = null, configProvenance = null,
            defaultsStaged = false, stagedDefaults = null, writeHashes = emptyMap(), writeOrigins = emptyMap(),
        )

        override suspend fun carryoverStatus(
            year: Int?,
            store: com.westmouthbay.useorlose.core.StoreFiles,
            configJson: String?,
        ): com.westmouthbay.useorlose.core.CarryoverStatusResult =
            com.westmouthbay.useorlose.core.CarryoverStatusResult(emptyList())

        override suspend fun acknowledgeCarryover(
            year: Int,
            store: com.westmouthbay.useorlose.core.StoreFiles,
            configJson: String?,
        ): com.westmouthbay.useorlose.core.MaintenanceResult =
            com.westmouthbay.useorlose.core.MaintenanceResult(emptyMap(), org.json.JSONObject())

        override suspend fun reconcilePreview(
            year: Int,
            store: com.westmouthbay.useorlose.core.StoreFiles,
        ): ReconcilePreview = ReconcilePreview(emptyList(), emptyList(), "", emptyMap())

        override suspend fun forceBalance(
            year: Int,
            date: LocalDate,
            category: String,
            hours: Double,
            comment: String,
            store: com.westmouthbay.useorlose.core.StoreFiles,
        ): com.westmouthbay.useorlose.core.MaintenanceResult =
            com.westmouthbay.useorlose.core.MaintenanceResult(emptyMap(), org.json.JSONObject())

        override suspend fun accrualChange(
            year: Int,
            category: String,
            effectiveDate: LocalDate,
            hours: Double,
            reason: String,
            store: com.westmouthbay.useorlose.core.StoreFiles,
        ): com.westmouthbay.useorlose.core.MaintenanceResult =
            com.westmouthbay.useorlose.core.MaintenanceResult(emptyMap(), org.json.JSONObject())

        override suspend fun expirationExtend(
            year: Int,
            transactionId: String,
            newDate: LocalDate,
            reason: String,
            store: com.westmouthbay.useorlose.core.StoreFiles,
            configJson: String?,
        ): com.westmouthbay.useorlose.core.MaintenanceResult =
            com.westmouthbay.useorlose.core.MaintenanceResult(emptyMap(), org.json.JSONObject())

        override suspend fun startingBalance(
            year: Int,
            category: String,
            hours: Double,
            reason: String,
            store: com.westmouthbay.useorlose.core.StoreFiles,
        ): com.westmouthbay.useorlose.core.MaintenanceResult =
            com.westmouthbay.useorlose.core.MaintenanceResult(emptyMap(), org.json.JSONObject())

        override suspend fun downloadHolidays(
            snapshot: StorageSnapshot,
            today: LocalDate,
        ): com.westmouthbay.useorlose.core.MaintenanceResult =
            com.westmouthbay.useorlose.core.MaintenanceResult(emptyMap(), org.json.JSONObject())
    }

    /** A canned creation bridge for the setup-proposal defaults seam. */
    private class FakeCreationBridge : CreationRead {
        var setupDefaultsResult: SetupDefaultsResult? = null
        var lastRequest: SetupDefaultsRequest? = null

        override suspend fun previewManual(request: ManualCreateRequest): CreationResult = error("unused")
        override suspend fun previewToday(request: TodayCreateRequest): CreationResult = error("unused")
        override suspend fun previewCarryover(request: CarryoverCreateRequest): CarryoverCreationResult = error("unused")

        override suspend fun setupDefaults(request: SetupDefaultsRequest): SetupDefaultsResult? {
            lastRequest = request
            return setupDefaultsResult
        }
    }

    private class FakeBridge : CoreRead {


        override suspend fun expirations(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            year: Int,
            asOf: LocalDate,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.ExpirationsResult =
            com.westmouthbay.useorlose.core.ExpirationsResult(year, emptyList())




        override suspend fun balanceSeries(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            year: Int,
            category: String,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.BalanceSeriesResult =
            com.westmouthbay.useorlose.core.BalanceSeriesResult(year, category, emptyList())

        override suspend fun cumulativeUsage(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            year: Int,
            categories: List<String>,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.CumulativeUsageResult =
            com.westmouthbay.useorlose.core.CumulativeUsageResult(year, categories, emptyList())


        override suspend fun monthReport(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            year: Int,
            month: Int,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.MonthReportResult =
            com.westmouthbay.useorlose.core.MonthReportResult(year, month, emptyList(), emptyMap())

        override suspend fun yearOverYear(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            month: Int,
            day: Int,
            category: String,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.YearOverYearResult =
            com.westmouthbay.useorlose.core.YearOverYearResult(month, day, category, emptyList())


        override suspend fun exportBackup(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            exportedAt: String,
            sourceLabel: String,
            localDate: LocalDate,
        ): String = "{}"


        override suspend fun validate(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
        ): com.westmouthbay.useorlose.core.ValidationResult =
            com.westmouthbay.useorlose.core.ValidationResult(emptyList())

        override suspend fun reports(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            year: Int,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.ReportsResult =
            com.westmouthbay.useorlose.core.ReportsResult(
                year, LocalDate.now(), LocalDate.now().plusDays(1),
                emptyMap(), emptyMap(), emptyMap(),
                com.westmouthbay.useorlose.core.ReportTotals(0.0, 0.0, 0.0, 0.0),
                emptyList(),
                emptyList(),
            )

        override suspend fun parental(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            year: Int,
            asOf: LocalDate,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.ParentalResult =
            com.westmouthbay.useorlose.core.ParentalResult(year, null, null, emptyList(), null, null, null, null, null, null, null, null, emptyList(), emptyList(), emptyList())

        override suspend fun reportResult(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            request: org.json.JSONObject,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.ReportResultEnvelope =
            error("reportResult is not exercised by this test")

        override suspend fun renderArtifact(request: org.json.JSONObject): com.westmouthbay.useorlose.core.RenderedArtifact =
            error("renderArtifact is not exercised by this test")

        override suspend fun renderHitRegions(request: org.json.JSONObject): com.westmouthbay.useorlose.core.RenderedHitRegions =
            error("renderHitRegions is not exercised by this test")

        override suspend fun categoryLabels(): List<com.westmouthbay.useorlose.core.CategoryLabel>? = null

        override suspend fun yearEndBalance(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            asOf: LocalDate,
            year: Int,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.ScheduledYearEndResult =
            com.westmouthbay.useorlose.core.ScheduledYearEndResult(
                scenario = "scheduled_year_end",
                projectTo = LocalDate.of(2027, 1, 9),
                balances = balancesByDate[asOf] ?: emptyMap(),
                useOrLose = com.westmouthbay.useorlose.core.UseOrLoseData(240.0, 240.0, 6.0, "projected_risk"),
                parental = null,
                warnings = emptyList(),
            )

        override suspend fun history(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            start: LocalDate,
            end: LocalDate,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.HistoryResult =
            com.westmouthbay.useorlose.core.HistoryResult(
                start = start,
                end = end,
                rows = emptyList(),
            )

        val balancesByDate = mutableMapOf<LocalDate, Map<String, Double>>()
        val failBalanceDates = mutableSetOf<LocalDate>()
        val balanceGates = mutableMapOf<LocalDate, CompletableDeferred<Unit>>()
        val payPeriodResults = mutableMapOf<LocalDate, PayPeriodDetailResult>()

        val balanceRequests = mutableListOf<LocalDate>()
        val monthRequests = mutableListOf<MonthViewRequest>()
        val payPeriodRequests = mutableListOf<LocalDate>()

        override suspend fun datedBalance(
            snapshot: StorageSnapshot,
            request: DatedBalanceRequest,
            localDate: LocalDate,
        ): DatedBalanceResult {
            balanceRequests += request.asOf
            balanceGates.remove(request.asOf)?.await()
            if (request.asOf in failBalanceDates) {
                throw CoreError.Read(
                    CoreError.LEAVE_YEAR_NOT_FOUND,
                    "as_of",
                    "No leave year covers ${request.asOf}.",
                )
            }
            val balances = checkNotNull(balancesByDate[request.asOf]) { "no fixture balance for ${request.asOf}" }
            return DatedBalanceResult(
                year = 2026,
                asOf = request.asOf,
                projected = false,
                projectTo = null,
                balances = balances,
                parental = null,
                warnings = emptyList(),
                useOrLose = null,
            )
        }

        override suspend fun monthView(
            snapshot: StorageSnapshot,
            request: MonthViewRequest,
            localDate: LocalDate,
        ): MonthViewResult {
            monthRequests += request
            return MonthViewResult(
                year = request.calendarYear,
                month = request.month,
                today = localDate,
                monthStart = LocalDate.of(request.calendarYear, request.month, 1),
                monthEnd = LocalDate.of(request.calendarYear, request.month, 1)
                    .withDayOfMonth(LocalDate.of(request.calendarYear, request.month, 1).lengthOfMonth()),
                calendarStart = LocalDate.of(request.calendarYear, request.month, 1),
                calendarEnd = LocalDate.of(request.calendarYear, request.month, 1)
                    .withDayOfMonth(LocalDate.of(request.calendarYear, request.month, 1).lengthOfMonth()),
                days = emptyList(),
                payPeriods = emptyList(),
                payDates = emptySet(),
                payPeriodEndDates = emptySet(),
                warnings = emptyList(),
            )
        }

        override suspend fun payPeriod(
            snapshot: StorageSnapshot,
            request: DateRequest,
            localDate: LocalDate,
        ): PayPeriodDetailResult {
            payPeriodRequests += request.date
            return checkNotNull(payPeriodResults[request.date]) { "no fixture period for ${request.date}" }
        }

        override suspend fun dayActivity(
            snapshot: StorageSnapshot,
            request: DateRequest,
            localDate: LocalDate,
        ): DayActivityResult = error("dayActivity is not consumed by I05 state tests")
    }

    private fun standardBridge(): FakeBridge = FakeBridge().apply {
        balancesByDate[jan13] = mapOf("annual" to 92.0, "sick" to 20.0)
        balancesByDate[jan16] = mapOf("annual" to 90.0, "sick" to 20.0)
        balancesByDate[jan22] = mapOf("annual" to 86.0, "sick" to 20.0)
        balancesByDate[jan24] = mapOf("annual" to 92.0, "sick" to 24.0)
        balancesByDate[jan25] = mapOf("annual" to 89.0, "sick" to 24.0)
        balancesByDate[jan4_2027] = mapOf("annual" to 233.0, "sick" to 120.0)
        payPeriodResults[jan24] = PayPeriodDetailResult(
            year = 2026,
            date = jan24,
            period = PeriodInfo(
                number = 1,
                startDate = LocalDate.parse("2026-01-11"),
                endDate = jan24,
                payDate = LocalDate.parse("2026-01-30"),
                accrualDate = jan24,
            ),
            activity = mapOf(
                "annual" to com.westmouthbay.useorlose.core.CategoryTotals(
                    earned = 6.0, used = 14.0, worked = 0.0, net = -8.0,
                ),
                "sick" to com.westmouthbay.useorlose.core.CategoryTotals(
                    earned = 4.0, used = 0.0, worked = 0.0, net = 4.0,
                ),
            ),
            endingBalances = mapOf("annual" to 92.0, "sick" to 24.0),
            warnings = emptyList(),
        )
    }

    // ---- cases -----------------------------------------------------------

    @Test
    fun launchShowsTodayAndFollowsToday() = runBlocking {
        val (root, coordinator) = publishedStore()
        val bridge = standardBridge()
        val before = storeTree(root)
        val vm = viewModel(coordinator, bridge)

        vm.onLaunch()
        vm.awaitIdle()

        val state = vm.state.value
        assertEquals(jan16, state.today)
        assertEquals(YearMonth.of(2026, 1), state.displayMonth)
        assertEquals(jan16, state.balanceDate)
        assertTrue(state.followsToday)
        assertEquals(jan16, state.balance?.asOf)
        assertEquals(90.0, state.balance?.balances?.get("annual")!!, 0.0)
        assertEquals(20.0, state.balance?.balances?.get("sick")!!, 0.0)
        assertEquals(YearMonth.of(2026, 1), state.monthFor)
        assertNull(state.balanceError)
        assertNull(state.monthError)
        assertEquals(before, storeTree(root))
    }

    @Test
    fun localDateAdvanceRefreshesCutoffWhileTodayFollows() = runBlocking {
        val (root, coordinator) = publishedStore()
        val bridge = standardBridge()
        bridge.balancesByDate[LocalDate.parse("2026-01-17")] =
            mapOf("annual" to 90.0, "sick" to 20.0)
        val before = storeTree(root)
        val vm = viewModel(coordinator, bridge)
        vm.onLaunch()
        vm.awaitIdle()

        vm.onLocalDateAdvance(LocalDate.parse("2026-01-17"))
        vm.awaitIdle()

        val state = vm.state.value
        assertEquals(LocalDate.parse("2026-01-17"), state.today)
        assertEquals(LocalDate.parse("2026-01-17"), state.balanceDate)
        assertEquals(90.0, state.balance?.balances?.get("annual")!!, 0.0)
        assertEquals(YearMonth.of(2026, 1), state.displayMonth)
        assertEquals(before, storeTree(root))
    }

    @Test
    fun localDateAdvancePreservesABrowsedMonth() = runBlocking {
        val (_, coordinator) = publishedStore()
        val bridge = standardBridge()
        bridge.balancesByDate[LocalDate.parse("2026-01-17")] =
            mapOf("annual" to 90.0, "sick" to 20.0)
        val vm = viewModel(coordinator, bridge)
        vm.onLaunch()
        vm.awaitIdle()

        vm.onSelectMonth(YearMonth.of(2026, 2))
        vm.awaitIdle()
        assertEquals(YearMonth.of(2026, 2), vm.state.value.displayMonth)
        val januaryRequestsBefore = bridge.monthRequests.count { it.month == 1 }

        vm.onLocalDateAdvance(LocalDate.parse("2026-01-17"))
        vm.awaitIdle()

        val state = vm.state.value
        assertEquals(YearMonth.of(2026, 2), state.displayMonth)
        assertEquals(LocalDate.parse("2026-01-17"), state.balanceDate)
        assertEquals(90.0, state.balance?.balances?.get("annual")!!, 0.0)
        assertEquals(januaryRequestsBefore, bridge.monthRequests.count { it.month == 1 })
    }

    // ---- issue #126 Part A: the TodayTicker signal -----------------------

    /**
     * A ticker over the mutable clock: each loop iteration parks on a gate
     * the test releases, so the "hourly" ticks run deterministically.
     */
    private fun tickerOver(
        clock: TimeSource,
        vm: CalendarViewModel,
        gates: MutableList<CompletableDeferred<Unit>>,
    ): TodayTicker = TodayTicker(
        scope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
        tickIntervalMillis = 3_600_000L,
        timeSource = clock,
        onDateChange = vm::onLocalDateAdvance,
        sleeper = {
            gates += CompletableDeferred()
            gates.last().await()
        },
    )

    @Test
    fun tickerSignalAdvancesTodayOnTheForegroundHourlyTick() = runBlocking {
        val (root, coordinator) = publishedStore()
        val bridge = standardBridge()
        bridge.balancesByDate[LocalDate.parse("2026-01-17")] =
            mapOf("annual" to 90.0, "sick" to 20.0)
        val before = storeTree(root)
        var today = "2026-01-16"
        val clock = TimeSource { LocalDate.parse(today) }
        val vm = CalendarViewModel(
            maintenance = FakeMaintenance(),
            bridge = bridge,
            creation = FakeCreationBridge(),
            store = coordinator,
            timeSource = clock,
            displaySettings = CalendarDisplaySettings(),
            providedScope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
        )
        vm.onLaunch()
        vm.awaitIdle()
        assertEquals(jan16, vm.state.value.today)

        val gates = mutableListOf<CompletableDeferred<Unit>>()
        val ticker = tickerOver(clock, vm, gates)
        ticker.onResumed()
        // The first check seeds the baseline; no redundant reload.
        assertEquals(jan16, vm.state.value.today)

        // A same-day hourly tick changes nothing.
        gates.removeAt(0).complete(Unit)
        vm.awaitIdle()
        assertEquals(jan16, vm.state.value.today)

        // The next hour crosses midnight: one fire moves today, the cutoff
        // and the balance; the displayed month stays put.
        today = "2026-01-17"
        gates.removeAt(0).complete(Unit)
        vm.awaitIdle()
        val state = vm.state.value
        assertEquals(LocalDate.parse("2026-01-17"), state.today)
        assertEquals(LocalDate.parse("2026-01-17"), state.balanceDate)
        assertEquals(90.0, state.balance?.balances?.get("annual")!!, 0.0)
        assertEquals(20.0, state.balance?.balances?.get("sick")!!, 0.0)
        assertEquals(YearMonth.of(2026, 1), state.displayMonth)
        // A read-only signal: the store tree is untouched.
        assertEquals(before, storeTree(root))
        ticker.cancel()
    }

    @Test
    fun tickerBackgroundPausesTheLoopAndResumeReChecksImmediately() = runBlocking {
        val (root, coordinator) = publishedStore()
        val bridge = standardBridge()
        bridge.balancesByDate[LocalDate.parse("2026-01-17")] =
            mapOf("annual" to 90.0, "sick" to 20.0)
        val before = storeTree(root)
        var today = "2026-01-16"
        val clock = TimeSource { LocalDate.parse(today) }
        val vm = CalendarViewModel(
            maintenance = FakeMaintenance(),
            bridge = bridge,
            creation = FakeCreationBridge(),
            store = coordinator,
            timeSource = clock,
            displaySettings = CalendarDisplaySettings(),
            providedScope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
        )
        vm.onLaunch()
        vm.awaitIdle()

        val gates = mutableListOf<CompletableDeferred<Unit>>()
        val ticker = tickerOver(clock, vm, gates)
        ticker.onResumed()
        gates.removeAt(0).complete(Unit)
        vm.awaitIdle()
        ticker.onPaused()

        // Midnight crosses while backgrounded: the cancelled in-flight tick
        // cannot fire, so nothing churns while paused.
        today = "2026-01-17"
        gates.forEach { it.complete(Unit) }
        vm.awaitIdle()
        assertEquals(jan16, vm.state.value.today)

        // Resume re-checks immediately and catches the missed midnight.
        ticker.onResumed()
        vm.awaitIdle()
        assertEquals(LocalDate.parse("2026-01-17"), vm.state.value.today)
        assertEquals(LocalDate.parse("2026-01-17"), vm.state.value.balanceDate)
        assertEquals(before, storeTree(root))
        ticker.cancel()
    }

    @Test
    fun confirmedDateLeavesTodayFollowingAndCancelPreservesIt() = runBlocking {
        val (root, coordinator) = publishedStore()
        val bridge = standardBridge()
        val before = storeTree(root)
        val vm = viewModel(coordinator, bridge)
        vm.onLaunch()
        vm.awaitIdle()

        vm.onChooseDate()
        vm.onPickerDaySelected(jan13)
        vm.onConfirmPicker()
        vm.awaitIdle()

        var state = vm.state.value
        assertEquals(jan13, state.balanceDate)
        assertFalse(state.followsToday)
        assertEquals(jan13, state.balance?.asOf)
        assertEquals(92.0, state.balance?.balances?.get("annual")!!, 0.0)
        assertEquals(20.0, state.balance?.balances?.get("sick")!!, 0.0)

        vm.onChooseDate()
        vm.onPickerDaySelected(jan24)
        vm.onCancelPicker()
        vm.awaitIdle()

        state = vm.state.value
        assertEquals(jan13, state.balanceDate)
        assertEquals(jan13, state.balance?.asOf)
        assertEquals(92.0, state.balance?.balances?.get("annual")!!, 0.0)
        assertNull(state.pickerDraft)
        assertNull(state.pickerMonth)
        assertEquals(before, storeTree(root))
    }

    @Test
    fun periodEndLoadsClosingBalancesAndPeriodDetail() = runBlocking {
        val (root, coordinator) = publishedStore()
        val bridge = standardBridge()
        val before = storeTree(root)
        val vm = viewModel(coordinator, bridge)
        vm.onLaunch()
        vm.awaitIdle()

        vm.onChooseDate()
        vm.onPickerDaySelected(jan24)
        vm.onConfirmPicker()
        vm.awaitIdle()

        val state = vm.state.value
        assertEquals(jan24, state.balanceDate)
        assertEquals(92.0, state.balance?.balances?.get("annual")!!, 0.0)
        assertEquals(24.0, state.balance?.balances?.get("sick")!!, 0.0)
        assertTrue(state.isProjected)
        assertEquals(jan24, state.periodFor)
        assertEquals(1, state.period?.period?.number)
        assertEquals(LocalDate.parse("2026-01-11"), state.period?.period?.startDate)
        assertEquals(LocalDate.parse("2026-01-30"), state.period?.period?.payDate)
        assertEquals(6.0, state.period?.activity?.get("annual")?.earned!!, 0.0)
        assertEquals(14.0, state.period?.activity?.get("annual")?.used!!, 0.0)
        assertEquals(4.0, state.period?.activity?.get("sick")?.earned!!, 0.0)
        assertEquals(0.0, state.period?.activity?.get("sick")?.used!!, 0.0)
        assertEquals(before, storeTree(root))
    }

    @Test
    fun futureDatesAreProjectedAndExactValuesMatch() = runBlocking {
        val (_, coordinator) = publishedStore()
        val bridge = standardBridge()
        val vm = viewModel(coordinator, bridge)
        vm.onLaunch()
        vm.awaitIdle()

        vm.onChooseDate()
        vm.onPickerDaySelected(jan22)
        vm.onConfirmPicker()
        vm.awaitIdle()
        var state = vm.state.value
        assertEquals(86.0, state.balance?.balances?.get("annual")!!, 0.0)
        assertEquals(20.0, state.balance?.balances?.get("sick")!!, 0.0)
        assertTrue(state.isProjected)
        assertNull(state.periodFor)

        vm.onChooseDate()
        vm.onPickerDaySelected(jan25)
        vm.onConfirmPicker()
        vm.awaitIdle()
        state = vm.state.value
        assertEquals(89.0, state.balance?.balances?.get("annual")!!, 0.0)
        assertEquals(24.0, state.balance?.balances?.get("sick")!!, 0.0)
        assertTrue(state.isProjected)

        vm.onChooseDate()
        vm.onPickerDaySelected(jan13)
        vm.onConfirmPicker()
        vm.awaitIdle()
        state = vm.state.value
        assertFalse(state.isProjected)
    }

    @Test
    fun failedRequestShowsUnavailableAndRetryRecovers() = runBlocking {
        val (_, coordinator) = publishedStore()
        val bridge = standardBridge()
        val vm = viewModel(coordinator, bridge)
        vm.onLaunch()
        vm.awaitIdle()

        bridge.failBalanceDates += jan22
        vm.onChooseDate()
        vm.onPickerDaySelected(jan22)
        vm.onConfirmPicker()
        vm.awaitIdle()

        var state = vm.state.value
        assertEquals(jan22, state.balanceDate)
        assertNull(state.balance)
        assertEquals(CoreError.LEAVE_YEAR_NOT_FOUND, state.balanceError?.code)
        assertFalse(state.balanceLoading)

        bridge.failBalanceDates -= jan22
        vm.onRetryBalance()
        vm.awaitIdle()

        state = vm.state.value
        assertEquals(jan22, state.balance?.asOf)
        assertEquals(86.0, state.balance?.balances?.get("annual")!!, 0.0)
        assertNull(state.balanceError)
    }

    @Test
    fun lateOlderResponseCannotReplaceNewerDate() = runBlocking {
        val (_, coordinator) = publishedStore()
        val bridge = standardBridge()
        val vm = viewModel(coordinator, bridge)
        vm.onLaunch()
        vm.awaitIdle()

        val gate = CompletableDeferred<Unit>()
        bridge.balanceGates[jan13] = gate

        vm.onChooseDate()
        vm.onPickerDaySelected(jan13)
        vm.onConfirmPicker()

        vm.onChooseDate()
        vm.onPickerDaySelected(jan22)
        vm.onConfirmPicker()

        // The Jan 22 read is not gated and completes first.
        var state = vm.state.value
        assertEquals(jan22, state.balance?.asOf)
        assertEquals(86.0, state.balance?.balances?.get("annual")!!, 0.0)

        // The held Jan 13 response arrives late and must be discarded.
        gate.complete(Unit)
        vm.awaitIdle()

        state = vm.state.value
        assertEquals(jan22, state.balanceDate)
        assertEquals(jan22, state.balance?.asOf)
        assertEquals(86.0, state.balance?.balances?.get("annual")!!, 0.0)
        assertNull(state.balanceError)
    }

    @Test
    fun jan2027ResolvesToThe2026LedgerAndBrowsingPreservesCutoff() = runBlocking {
        val (_, coordinator) = publishedStore()
        val bridge = standardBridge()
        val vm = viewModel(coordinator, bridge)
        vm.onLaunch()
        vm.awaitIdle()

        vm.onChooseDate()
        vm.onPickerDaySelected(jan4_2027)
        vm.onConfirmPicker()
        vm.awaitIdle()

        var state = vm.state.value
        assertEquals(jan4_2027, state.balanceDate)
        assertEquals(233.0, state.balance?.balances?.get("annual")!!, 0.0)
        assertEquals(120.0, state.balance?.balances?.get("sick")!!, 0.0)

        vm.onSelectMonth(YearMonth.of(2027, 1))
        vm.awaitIdle()

        state = vm.state.value
        assertEquals(YearMonth.of(2027, 1), state.displayMonth)
        assertEquals(jan4_2027, state.balanceDate)
        assertEquals(jan4_2027, state.balance?.asOf)
        val monthRequest = bridge.monthRequests.last()
        assertEquals(2026, monthRequest.year)
        assertEquals(1, monthRequest.month)
        assertEquals(2027, monthRequest.calendarYear)

        vm.onOpenDay(jan9_2027)
        state = vm.state.value
        assertEquals(jan9_2027, state.selectedDay)
        assertEquals(jan4_2027, state.balanceDate)
        vm.onCloseDay()
        assertNull(vm.state.value.selectedDay)
    }

    @Test
    fun menuTodayRestoresMonthAndCutoff() = runBlocking {
        val (_, coordinator) = publishedStore()
        val bridge = standardBridge()
        val vm = viewModel(coordinator, bridge)
        vm.onLaunch()
        vm.awaitIdle()

        vm.onChooseDate()
        vm.onPickerDaySelected(jan13)
        vm.onConfirmPicker()
        vm.awaitIdle()
        vm.onSelectMonth(YearMonth.of(2026, 2))
        vm.awaitIdle()

        vm.onMenuToday()
        vm.awaitIdle()

        val state = vm.state.value
        assertEquals(jan16, state.today)
        assertEquals(YearMonth.of(2026, 1), state.displayMonth)
        assertEquals(jan16, state.balanceDate)
        assertTrue(state.followsToday)
        assertEquals(90.0, state.balance?.balances?.get("annual")!!, 0.0)
        assertEquals(YearMonth.of(2026, 1), state.monthFor)
    }

    @Test
    fun pickerShortcutsComeFromStoredPeriods() = runBlocking {
        val (_, coordinator) = publishedStore()
        val bridge = standardBridge()
        val vm = viewModel(coordinator, bridge)
        vm.onLaunch()
        vm.awaitIdle()

        val shortcuts = vm.nearbyPayPeriodEnds(jan16)
        assertEquals(listOf(jan24, feb7), shortcuts.map { it.end })
        assertEquals(listOf(1, 2), shortcuts.map { it.number })

        val lastOnly = vm.nearbyPayPeriodEnds(jan9_2027)
        assertEquals(listOf(jan9_2027), lastOnly.map { it.end })
        assertEquals(listOf(26), lastOnly.map { it.number })

        vm.onChooseDate()
        vm.onPickerShortcutSelected(feb7)
        var state = vm.state.value
        assertEquals(feb7, state.pickerDraft)
        assertEquals(YearMonth.of(2026, 2), state.pickerMonth)

        vm.onCancelPicker()
        state = vm.state.value
        assertEquals(jan16, state.balanceDate)
    }

    @Test
    fun pickerLoadsItsOwnMonthAndReAnchorsShortcuts() = runBlocking {
        val (_, coordinator) = publishedStore()
        val bridge = standardBridge()
        val vm = viewModel(coordinator, bridge)
        vm.onLaunch()
        vm.awaitIdle()

        vm.onChooseDate()
        vm.awaitIdle()
        var state = vm.state.value
        assertEquals(YearMonth.of(2026, 1), state.pickerMonthFor)
        assertEquals(jan16, state.pickerAnchor)

        vm.onPickerMonthChanged(YearMonth.of(2026, 2))
        vm.awaitIdle()
        state = vm.state.value
        assertEquals(YearMonth.of(2026, 2), state.pickerMonthFor)
        // Navigating the picker re-anchors on the month's first day.
        assertEquals(LocalDate.parse("2026-02-01"), state.pickerAnchor)
        val reanchored = vm.nearbyPayPeriodEnds(state.pickerAnchor!!)
        assertEquals(
            listOf(LocalDate.parse("2026-02-07"), LocalDate.parse("2026-02-21")),
            reanchored.map { it.end },
        )
    }

    @Test
    fun pickerShortcutKeepsTheAnchorStableAndConfirmCommits() = runBlocking {
        val (_, coordinator) = publishedStore()
        val bridge = standardBridge()
        bridge.balancesByDate[feb7] = mapOf("annual" to 80.0, "sick" to 28.0)
        val vm = viewModel(coordinator, bridge)
        vm.onLaunch()
        vm.awaitIdle()

        vm.onChooseDate()
        vm.awaitIdle()
        vm.onPickerShortcutSelected(feb7)
        vm.awaitIdle()
        var state = vm.state.value
        assertEquals(feb7, state.pickerDraft)
        assertEquals(YearMonth.of(2026, 2), state.pickerMonth)
        // The shortcut list stays anchored on the committed cutoff.
        assertEquals(jan16, state.pickerAnchor)

        vm.onConfirmPicker()
        vm.awaitIdle()
        state = vm.state.value
        assertEquals(feb7, state.balanceDate)
        assertFalse(state.followsToday)
        assertEquals(80.0, state.balance?.balances?.get("annual")!!, 0.0)
        assertNull(state.pickerDraft)
        assertNull(state.pickerMonth)
    }

    @Test
    fun leaveYearEndComesFromTheSnapshot() = runBlocking {
        val (_, coordinator) = publishedStore()
        val bridge = standardBridge()
        val vm = viewModel(coordinator, bridge)
        vm.onLaunch()
        vm.awaitIdle()

        assertEquals(jan9_2027, vm.leaveYearEndFor(jan9_2027))
        assertEquals(jan9_2027, vm.leaveYearEndFor(jan4_2027))
        assertNull(vm.leaveYearEndFor(LocalDate.parse("2030-05-05")))
    }

    @Test
    fun unavailableStoreReportsErrorsWithoutCrashing() = runBlocking {
        val emptyRoot = tmp.newFolder("empty-store")
        val coordinator = StoreCoordinator(emptyRoot)
        val bridge = standardBridge()
        val vm = viewModel(coordinator, bridge)
        vm.onLaunch()
        vm.awaitIdle()

        val state = vm.state.value
        assertTrue(state.balanceError is CoreError.Unexpected)
        assertTrue(state.monthError is CoreError.Unexpected)
        assertTrue(state.setupRequired)
        assertNull(state.recovery)
    }

    @Test
    fun firstSetupRefreshClearsWelcomeBeforeTheStoreReloads() = runBlocking {
        val store = StoreCoordinator(tmp.newFolder("first-setup"))
        val vm = viewModel(store, standardBridge())
        vm.onLaunch()
        vm.awaitIdle()
        assertTrue(vm.state.value.setupRequired)

        val candidate = StoreCandidate(fixtureNames.associateWith(::resource))
        assertTrue(store.publish(candidate, null, "setup") is PublishResult.Published)
        vm.refreshAfterSetup()
        assertFalse(vm.state.value.setupRequired)
        vm.awaitIdle()
        assertEquals(jan16, vm.state.value.balanceDate)
        assertFalse(vm.state.value.setupRequired)
    }

    @Test
    fun malformedMetadataIsSkippedGracefully() {
        val goodYear = resource("leave_years/2026.json")
        val snapshot = StorageSnapshot(
            generationId = "malformed",
            files = mapOf(
                "leave_years/2026.json" to goodYear,
                // Oversized year digits that overflow Int.
                "leave_years/99999999999999999999.json" to goodYear,
                // A year whose bounds parse but whose periods are unusable.
                "leave_years/2027.json" to """
                    {
                      "leave_year": 2027,
                      "leave_year_start": "2027-01-10",
                      "leave_year_end": "2028-01-13",
                      "pay_periods": [
                        {"start_date": "2027-01-10", "end_date": "2027-01-23",
                         "pay_date": "nonsense", "pay_period_number": "one"},
                        {"start_date": "broken", "end_date": "2027-02-06",
                         "pay_period_number": 2}
                      ]
                    }
                """.trimIndent(),
                "leave_years/not-a-year.json" to goodYear,
            ),
        )
        val parsed = parseYearMetadata(snapshot)
        assertEquals(setOf(2026, 2027), parsed.keys)
        assertEquals(26, parsed.getValue(2026).periods.size)
        val year2027 = parsed.getValue(2027)
        assertEquals(LocalDate.parse("2028-01-13"), year2027.end)
        // Only the period with valid bounds survives; the string number and
        // nonsense pay date degrade to null, and the broken-dates period is
        // skipped.
        assertEquals(1, year2027.periods.size)
        assertNull(year2027.periods.single().number)
        assertNull(year2027.periods.single().payDate)
    }
}
