package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.CarryoverCreateRequest
import com.westmouthbay.useorlose.core.CarryoverCreationResult
import com.westmouthbay.useorlose.core.CarryoverLot
import com.westmouthbay.useorlose.core.CarryoverPreview
import com.westmouthbay.useorlose.core.CarryoverReduction
import com.westmouthbay.useorlose.core.CreationPreview
import com.westmouthbay.useorlose.core.CreationRead
import com.westmouthbay.useorlose.core.CreationResult
import com.westmouthbay.useorlose.core.ManualCreateRequest
import com.westmouthbay.useorlose.core.NextAccrual
import com.westmouthbay.useorlose.core.TimeSource
import com.westmouthbay.useorlose.core.TodayCreateRequest
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StoreDigest
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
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
import java.nio.file.Files
import java.time.LocalDate

private fun testLedger(year: Int, start: String): String {
    val startDate = LocalDate.parse(start)
    val periods = org.json.JSONArray()
    var currentStart = startDate
    for (number in 1..26) {
        val end = currentStart.plusDays(13)
        periods.put(
            JSONObject()
                .put("pay_period_number", number)
                .put("start_date", currentStart.toString())
                .put("end_date", end.toString())
                .put("pay_date", end.plusDays(6).toString())
                .put("accrual_date", end.toString()),
        )
        currentStart = end.plusDays(1)
    }
    val ledger = JSONObject()
        .put("schema_version", 1)
        .put("leave_year", year)
        .put("leave_year_start", start)
        .put("leave_year_end", currentStart.minusDays(1).toString())
        .put("pay_period_count", 26)
        .put("pay_periods", periods)
        .put("annual_leave_accrual_hours", 1.25)
        .put("sick_leave_accrual_hours", 4.0)
        .put("starting_balances", JSONObject().put("travel_comp", 40.0))
        .put("carryover_from_previous_year", JSONObject())
        .put("transactions", org.json.JSONArray())
        .put("initialization", JSONObject())
        .put("rollover_status", JSONObject())
    return ledger.toString()
}

/**
 * The setup state machine against the real I04 writer: preview, confirm,
 * merge-with-existing, cancel, stale base, midnight rollover and duplicate
 * confirmation. The fake creation bridge returns a minimal schema-v1 ledger.
 */
class SetupViewModelTest {

    @get:Rule
    val tmp = TemporaryFolder()


    private class FakeCreation : CreationRead {
        val requests = mutableListOf<Pair<String, String>>()
        var failPreview = false
        var includeConfig = false
        var beforeManual: suspend (ManualCreateRequest) -> Unit = {}
        var beforeToday: (TodayCreateRequest) -> Unit = {}
        var canonicalCarryoverPeriods = 26
        val carryoverOverrides = mutableListOf<Int?>()

        override suspend fun previewManual(request: ManualCreateRequest): CreationResult {
            requests += "manual" to request.leaveYearStart.toString()
            beforeManual(request)
            if (failPreview) {
                throw com.westmouthbay.useorlose.core.CoreError.Read(
                    "INVALID_HOURS",
                    "hours",
                    "Hours must be nonnegative.",
                )
            }
            val files = mutableMapOf(
                "leave_years/${request.year}.json" to testLedger(request.year, request.leaveYearStart.toString()),
            )
            if (includeConfig) {
                files["config.json"] = "{\"schema_version\":1}"
            }
            return CreationResult(
                files = files,
                preview = CreationPreview(
                    year = request.year,
                    start = request.leaveYearStart,
                    end = request.leaveYearStart.plusDays(26 * 14 - 1),
                    payPeriodCount = request.payPeriods ?: 26,
                    firstPayPeriod = request.leaveYearStart,
                    annualAccrual = request.annualAccrual,
                    sickAccrual = request.sickAccrual,
                    openings = request.balances,
                    nextAccrual = null,
                ),
            )
        }

        override suspend fun previewToday(request: TodayCreateRequest): CreationResult {
            requests += "today" to request.today.toString()
            beforeToday(request)
            return CreationResult(
                files = mapOf(
                    "leave_years/${request.year}.json" to testLedger(request.year, request.leaveYearStart.toString()),
                ),
                preview = CreationPreview(
                    year = request.year,
                    start = request.leaveYearStart,
                    end = request.leaveYearStart.plusDays(26 * 14 - 1),
                    payPeriodCount = request.payPeriods ?: 26,
                    firstPayPeriod = request.leaveYearStart,
                    annualAccrual = request.annualAccrual,
                    sickAccrual = request.sickAccrual,
                    openings = request.targets,
                    nextAccrual = NextAccrual(request.today.plusDays(11), request.annualAccrual, request.sickAccrual),
                ),
            )
        }

        override suspend fun previewCarryover(request: CarryoverCreateRequest): CarryoverCreationResult {
            requests += "carryover" to request.sourceYear.toString()
            carryoverOverrides += request.payPeriods
            // The fake mirrors the fingerprint contract: it changes when the
            // source changes, so a stale confirm re-derives a new value.
            val fingerprint = "fp:" + request.store.files.getValue("leave_years/${request.sourceYear}.json").hashCode()
            val count = request.payPeriods ?: canonicalCarryoverPeriods
            val start = LocalDate.parse("2027-01-10")
            return CarryoverCreationResult(
                files = mapOf(
                    "leave_years/${request.year}.json" to testLedger(request.year, "2027-01-10"),
                ),
                preview = CarryoverPreview(
                    year = request.year,
                    sourceYear = request.sourceYear,
                    sourceStart = LocalDate.parse("2026-01-11"),
                    sourceEnd = LocalDate.parse("2027-01-09"),
                    start = start,
                    end = start.plusDays(count * 14L - 1),
                    payPeriodCount = count,
                    firstPayPeriod = start,
                    annualAccrual = 0.0,
                    sickAccrual = 4.0,
                    openings = mapOf("annual" to 240.0, "sick" to 600.0, "credit" to 24.0),
                    reductions = listOf(
                        CarryoverReduction("annual", 40.0, "cap"),
                        CarryoverReduction("credit", 6.0, "cap"),
                    ),
                    lots = listOf(CarryoverLot("travel_comp", 40.0, 2026, "lot-1", null)),
                    warnings = emptyList(),
                    sourceFingerprint = "src",
                    previewFingerprint = fingerprint,
                ),
            )
        }
    }

    private fun storeTree(root: File): Map<String, String> =
        Files.walk(root.toPath())
            .filter { Files.isRegularFile(it) }
            .toList()
            .associate { it.toString() to it.toFile().readText(Charsets.UTF_8) }

    private fun viewModel(
        coordinator: StoreCoordinator,
        bridge: FakeCreation,
        today: String = "2026-01-16",
    ): SetupViewModel = SetupViewModel(
        creation = bridge,
        store = coordinator,
        timeSource = TimeSource.fixed(today),
        providedScope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
    )

    private fun proposal() = SetupProposal(
        year = 2027,
        leaveYearStart = "2027-01-10",
        payPeriods = 26,
        annualAccrual = "1.25",
        sickAccrual = "4",
    )

    @Test
    fun previewThenConfirmPublishesTheYear() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val bridge = FakeCreation().apply { includeConfig = true }
        val vm = viewModel(coordinator, bridge)
        vm.begin({ proposal() }, resumeDate = null)
        vm.onChooseStartOfYear()
        vm.onOpeningChanged("travel_comp", "40")
        vm.onPreview()
        vm.awaitIdle()

        val state = vm.state.value
        assertEquals(SetupStep.REVIEW, state.step)
        assertEquals(LocalDate.parse("2027-01-10"), state.preview?.start)

        vm.onConfirm()
        vm.awaitIdle()

        assertTrue(vm.state.value.published)
        val opened = coordinator.open()
        assertTrue(opened is OpenResult.Ready)
        val files = (opened as OpenResult.Ready).snapshot.files
        assertTrue(files.containsKey("leave_years/2027.json"))
        assertTrue(files.containsKey("config.json"))
    }

    @Test
    fun confirmMergesTheExistingStoreFiles() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        // Publish an existing year first.
        val existing = StoreCandidate()
        existing.put("config.json", "{\"schema_version\":1,\"defaults\":{}}")
        existing.put(
            "leave_years/2026.json",
            testLedger(2026, "2026-01-11"),
        )
        assertTrue(
            runBlocking { coordinator.publish(existing, null, "base") } is PublishResult.Published,
        )
        val bridge = FakeCreation()
        val vm = viewModel(coordinator, bridge)
        vm.begin({ proposal() }, resumeDate = null)
        vm.onChooseStartOfYear()
        vm.onPreview()
        vm.awaitIdle()
        vm.onConfirm()
        vm.awaitIdle()

        assertTrue(vm.state.value.published)
        val files = (coordinator.open() as OpenResult.Ready).snapshot.files
        assertTrue(files.containsKey("leave_years/2026.json"))
        assertTrue(files.containsKey("leave_years/2027.json"))
        // The existing config is preserved, not replaced.
        assertEquals("{\"schema_version\":1,\"defaults\":{}}", files["config.json"])
    }

    @Test
    fun carryoverChoiceAppearsOnlyWithAnAdjacentSource() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val existing = StoreCandidate()
        existing.put("config.json", "{\"schema_version\":1,\"defaults\":{}}")
        existing.put("leave_years/2026.json", testLedger(2026, "2026-01-11"))
        assertTrue(runBlocking { coordinator.publish(existing, null, "base") } is PublishResult.Published)

        val vm = viewModel(coordinator, FakeCreation())
        vm.begin({ proposal() }, resumeDate = null)
        vm.awaitIdle()
        assertEquals(2026, vm.state.value.carryoverSourceYear)

        val emptyRoot = tmp.newFolder("empty")
        val emptyVm = viewModel(StoreCoordinator(emptyRoot), FakeCreation())
        emptyVm.begin({ proposal() }, resumeDate = null)
        emptyVm.awaitIdle()
        assertNull(emptyVm.state.value.carryoverSourceYear)
    }

    @Test
    fun carryoverPreviewThenConfirmPublishesAndPreservesTheSource() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val existing = StoreCandidate()
        existing.put("config.json", "{\"schema_version\":1,\"defaults\":{}}")
        existing.put("leave_years/2026.json", testLedger(2026, "2026-01-11"))
        assertTrue(runBlocking { coordinator.publish(existing, null, "base") } is PublishResult.Published)
        val sourceBefore = (coordinator.open() as OpenResult.Ready).snapshot.files["leave_years/2026.json"]

        val vm = viewModel(coordinator, FakeCreation())
        vm.begin({ proposal() }, resumeDate = null)
        vm.awaitIdle()
        vm.onChooseCarryover()
        vm.awaitIdle()

        val state = vm.state.value
        assertEquals(SetupStep.CARRYOVER_REVIEW, state.step)
        assertEquals(240.0, state.carryoverPreview?.openings?.get("annual") ?: 0.0, 0.0001)
        assertEquals(2, state.carryoverPreview?.reductions?.size)

        vm.onCarryoverConfirm()
        vm.awaitIdle()

        assertTrue(vm.state.value.published)
        val files = (coordinator.open() as OpenResult.Ready).snapshot.files
        assertTrue(files.containsKey("leave_years/2027.json"))
        // The source ledger stays byte-identical.
        assertEquals(sourceBefore, files["leave_years/2026.json"])
    }

    @Test
    fun staleCarryoverConfirmationRefreshesAndRequiresANewConfirm() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val existing = StoreCandidate()
        existing.put("config.json", "{\"schema_version\":1,\"defaults\":{}}")
        existing.put("leave_years/2026.json", testLedger(2026, "2026-01-11"))
        assertTrue(runBlocking { coordinator.publish(existing, null, "base") } is PublishResult.Published)

        val vm = viewModel(coordinator, FakeCreation())
        vm.begin({ proposal() }, resumeDate = null)
        vm.awaitIdle()
        vm.onChooseCarryover()
        vm.awaitIdle()
        val reviewed = vm.state.value.carryoverPreview?.previewFingerprint

        // A competing change republishes the source with different bytes,
        // advancing the generation like another writer would.
        val baseBefore = (coordinator.open() as OpenResult.Ready).snapshot.generationId
        val changed = StoreCandidate()
        changed.put("config.json", "{\"schema_version\":1,\"defaults\":{}}")
        changed.put(
            "leave_years/2026.json",
            testLedger(2026, "2026-01-11").replace("\"sick_leave_accrual_hours\":4", "\"sick_leave_accrual_hours\":6"),
        )
        assertTrue(runBlocking { coordinator.publish(changed, baseBefore, "base2") } is PublishResult.Published)

        vm.onCarryoverConfirm()
        vm.awaitIdle()

        val state = vm.state.value
        assertTrue(state.stale)
        assertFalse(state.published)
        assertTrue(state.carryoverPreview?.previewFingerprint != reviewed)
        assertFalse((coordinator.open() as OpenResult.Ready).snapshot.files.containsKey("leave_years/2027.json"))

        // A fresh confirmation against the refreshed preview publishes once.
        vm.onCarryoverConfirm()
        vm.awaitIdle()
        assertTrue(vm.state.value.published)
    }

    @Test
    fun carryoverRefreshesForAnUnrelatedGenerationChangeAndKeepsTheCanonicalSchedule() = runBlocking {
        val store = StoreCoordinator(tmp.newFolder("store"))
        val initial = StoreCandidate()
            .put("config.json", """{"schema_version":1}""")
            .put("leave_years/2026.json", testLedger(2026, "2026-01-11"))
        val first = store.publish(initial, null, "base") as PublishResult.Published
        val bridge = FakeCreation().apply { canonicalCarryoverPeriods = 27 }
        val vm = viewModel(store, bridge)
        vm.begin({ proposal() }, resumeDate = null)
        vm.awaitIdle()
        vm.onChooseCarryover()
        vm.awaitIdle()
        val review = checkNotNull(vm.state.value.carryoverPreview)
        assertEquals(27, review.payPeriodCount)

        val concurrent = StoreCandidate(initial.files())
            .put("holiday_cache/unrelated.json", """{"schema_version":1,"holidays":[]}""")
        val second = store.publish(concurrent, first.generationId, "concurrent") as PublishResult.Published
        vm.onCarryoverConfirm()
        vm.awaitIdle()
        assertTrue(vm.state.value.stale)
        assertEquals(review.previewFingerprint, vm.state.value.carryoverPreview?.previewFingerprint)
        assertEquals(second.generationId, vm.state.value.previewedBase)
        assertEquals(concurrent.files(), (store.open() as OpenResult.Ready).snapshot.files)

        vm.onCarryoverPayPeriodsChanged(26)
        vm.awaitIdle()
        assertEquals(26, vm.state.value.carryoverPreview?.payPeriodCount)
        vm.onCarryoverConfirm()
        vm.awaitIdle()
        assertTrue(vm.state.value.published)
        assertEquals(listOf(null, null, 26, 26), bridge.carryoverOverrides)
    }

    @Test
    fun carryoverConfirmRejectsAnExistingDestination() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val existing = StoreCandidate()
        existing.put("config.json", "{\"schema_version\":1,\"defaults\":{}}")
        existing.put("leave_years/2026.json", testLedger(2026, "2026-01-11"))
        existing.put("leave_years/2027.json", testLedger(2027, "2027-01-10"))
        assertTrue(runBlocking { coordinator.publish(existing, null, "base") } is PublishResult.Published)
        val destinationBefore = (coordinator.open() as OpenResult.Ready).snapshot.files["leave_years/2027.json"]

        val vm = viewModel(coordinator, FakeCreation())
        vm.begin({ proposal() }, resumeDate = null)
        vm.awaitIdle()
        vm.onChooseCarryover()
        vm.awaitIdle()
        vm.onCarryoverConfirm()
        vm.awaitIdle()

        assertFalse(vm.state.value.published)
        assertEquals("DESTINATION_EXISTS", (vm.state.value.error as? com.westmouthbay.useorlose.core.CoreError.Read)?.code)
        assertEquals(destinationBefore, (coordinator.open() as OpenResult.Ready).snapshot.files["leave_years/2027.json"])
    }

    @Test
    fun cancelAndPreviewWriteNothing() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val existing = StoreCandidate()
        existing.put("config.json", "{\"schema_version\":1,\"defaults\":{}}")
        existing.put("leave_years/2026.json", testLedger(2026, "2026-01-11"))
        assertTrue(
            runBlocking { coordinator.publish(existing, null, "base") } is PublishResult.Published,
        )
        val before = storeTree(root)

        val bridge = FakeCreation()
        val vm = viewModel(coordinator, bridge)
        vm.begin({ proposal() }, resumeDate = null)
        vm.onChooseStartOfYear()
        vm.onPreview()
        vm.awaitIdle()
        vm.onCancel()

        assertEquals(before, storeTree(root))
        assertFalse(vm.state.value.published)
    }

    @Test
    fun staleBaseForcesAReviewAndWritesNothing() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val base = StoreCandidate()
        base.put("config.json", "{\"schema_version\":1,\"defaults\":{}}")
        base.put("leave_years/2026.json", testLedger(2026, "2026-01-11"))
        assertTrue(
            runBlocking { coordinator.publish(base, null, "base") } is PublishResult.Published,
        )

        val bridge = FakeCreation()
        val vm = viewModel(coordinator, bridge)
        vm.begin({ proposal() }, resumeDate = null)
        vm.onChooseStartOfYear()
        vm.onPreview()
        vm.awaitIdle()

        // A competing publish changes the active generation.
        val current = (coordinator.open() as OpenResult.Ready).snapshot.generationId
        val competing = StoreCandidate()
        competing.put("config.json", "{\"schema_version\":1,\"defaults\":{\"workday_start\":\"08:00\"}}")
        competing.put("leave_years/2026.json", testLedger(2026, "2026-01-11"))
        assertTrue(
            runBlocking {
                coordinator.publish(competing, expectedBase = current, fingerprint = "competing")
            } is PublishResult.Published,
        )

        vm.onConfirm()
        vm.awaitIdle()

        assertFalse(vm.state.value.published)
        assertTrue(vm.state.value.stale)
        val files = (coordinator.open() as OpenResult.Ready).snapshot.files
        assertFalse(files.containsKey("leave_years/2027.json"))
        assertEquals(StoreDigest.treeOfStrings(files), vm.state.value.previewedBase)
        assertEquals(2, bridge.requests.size)
        vm.onConfirm()
        vm.awaitIdle()
        assertTrue(vm.state.value.published)
        val after = (coordinator.open() as OpenResult.Ready).snapshot.files
        assertEquals(files.getValue("config.json"), after.getValue("config.json"))
        assertTrue(after.containsKey("leave_years/2027.json"))
    }

    @Test
    fun manualPreviewCannotAdoptANewerBaseOrOverwriteItsDestination() = runBlocking {
        val root = tmp.newFolder("store")
        val store = StoreCoordinator(root)
        val original = mapOf(
            "config.json" to """{"schema_version":1,"defaults":{}}""",
            "leave_years/2026.json" to testLedger(2026, "2026-01-11"),
        )
        val first = store.publish(StoreCandidate(original), null, "base") as PublishResult.Published
        val started = CompletableDeferred<ManualCreateRequest>()
        val finish = CompletableDeferred<Unit>()
        val bridge = FakeCreation().apply {
            beforeManual = {
                started.complete(it)
                finish.await()
            }
        }
        val vm = viewModel(store, bridge)
        vm.begin({ proposal() }, resumeDate = null)
        vm.onChooseStartOfYear()
        vm.onPreview()
        assertEquals(original.getValue("config.json"), withTimeout(5_000) { started.await() }.configJson)

        val concurrent = StoreCandidate(original)
            .put("config.json", """{"schema_version":1,"marker":"competing"}""")
            .put("leave_years/2027.json", testLedger(2027, "2027-01-10"))
        assertTrue(store.publish(concurrent, first.generationId, "competing") is PublishResult.Published)
        val before = storeTree(root)
        finish.complete(Unit)
        vm.awaitIdle()
        assertEquals(first.generationId, vm.state.value.previewedBase)

        vm.onConfirm()
        vm.awaitIdle()
        assertFalse(vm.state.value.published)
        assertEquals("DESTINATION_EXISTS", vm.state.value.error?.code)
        assertNull(vm.state.value.previewedFiles)
        assertEquals(before, storeTree(root))
    }

    @Test
    fun cancelledManualPreviewDoesNotReopenItsReview() = runBlocking {
        val root = tmp.newFolder("store")
        val store = StoreCoordinator(root)
        val started = CompletableDeferred<Unit>()
        val finish = CompletableDeferred<Unit>()
        val bridge = FakeCreation().apply {
            beforeManual = {
                started.complete(Unit)
                finish.await()
            }
        }
        val vm = viewModel(store, bridge)
        vm.begin({ proposal() }, resumeDate = null)
        vm.onChooseStartOfYear()
        vm.onPreview()
        withTimeout(5_000) { started.await() }
        vm.onCancel()
        finish.complete(Unit)
        vm.awaitIdle()
        vm.onConfirm()

        assertEquals(SetupStep.METHOD, vm.state.value.step)
        assertNull(vm.state.value.previewedFiles)
        assertEquals(OpenResult.Empty, store.open())
    }

    @Test
    fun midnightDuringTodayPreviewKeepsTheDateAndInputsBoundToTheReview() = runBlocking {
        val store = StoreCoordinator(tmp.newFolder("store"))
        var today = "2026-02-10"
        val bridge = FakeCreation().apply { beforeToday = { today = "2026-02-11" } }
        val vm = SetupViewModel(
            creation = bridge,
            store = store,
            timeSource = TimeSource { LocalDate.parse(today) },
            providedScope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
        )
        vm.begin({ proposal() }, resumeDate = null)
        vm.onChooseToday()
        vm.onTargetChanged("annual", "80")
        vm.onTargetChanged("sick", "24")
        vm.onTargetChanged("credit", "2.25")
        vm.onPreview()
        vm.awaitIdle()
        assertEquals("2026-02-10", vm.state.value.previewedToday)

        vm.onConfirm()
        vm.awaitIdle()
        assertTrue(vm.state.value.stale)
        assertEquals("2026-02-11", vm.state.value.previewedToday)
        assertEquals(mapOf("annual" to 80.0, "sick" to 24.0, "credit" to 2.25), vm.state.value.preview?.openings)
        assertEquals(OpenResult.Empty, store.open())
    }

    @Test
    fun midnightRolloverRefreshesThePreview() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val bridge = FakeCreation()
        var today = "2026-01-16"
        val vm = SetupViewModel(
            creation = bridge,
            store = coordinator,
            timeSource = TimeSource { LocalDate.parse(today) },
            providedScope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
        )
        vm.begin({ proposal() }, resumeDate = null)
        vm.onChooseStartOfYear()
        vm.onPreview()
        vm.awaitIdle()
        assertEquals(1, bridge.requests.size)

        today = "2026-01-17"
        vm.onConfirm()
        vm.awaitIdle()

        assertTrue(vm.state.value.stale)
        // The preview refreshed with the new local day.
        assertTrue(bridge.requests.size >= 2)
    }

    @Test
    fun duplicateConfirmationCannotPublishTwice() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val bridge = FakeCreation().apply { includeConfig = true }
        val vm = viewModel(coordinator, bridge)
        vm.begin({ proposal() }, resumeDate = null)
        vm.onChooseStartOfYear()
        vm.onPreview()
        vm.awaitIdle()
        vm.onConfirm()
        vm.awaitIdle()
        assertTrue(vm.state.value.published)

        vm.onConfirm()
        vm.awaitIdle()
        // A repeated confirmation is a no-op: the first ledger stands.
        assertTrue(vm.state.value.published)
        assertFalse(vm.state.value.stale)
        val generations = (coordinator.open() as OpenResult.Ready).snapshot.files
            .count { it.key == "leave_years/2027.json" }
        assertEquals(1, generations)
    }

    @Test
    fun invalidHoursAreRejectedWithoutAPreviewCall() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val bridge = FakeCreation()
        val vm = viewModel(coordinator, bridge)
        vm.begin({ proposal() }, resumeDate = null)
        vm.onChooseStartOfYear()
        vm.onOpeningChanged("annual", "abc")
        vm.onPreview()
        vm.awaitIdle()

        assertNull(vm.state.value.preview)
        assertEquals("INVALID_REQUEST", vm.state.value.error?.code)
        assertTrue(bridge.requests.isEmpty())
    }

    @Test
    fun invalidScheduleAndHoursAreHighlightedPerField() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val bridge = FakeCreation()
        val vm = viewModel(coordinator, bridge)
        vm.begin({ proposal() }, resumeDate = null)
        vm.onChooseStartOfYear()
        vm.onStartChanged("")
        vm.onAnnualRateSelected(AccrualRateChoice.CUSTOM)
        vm.onAnnualCustomChanged("six")
        vm.onSickRateSelected(AccrualRateChoice.CUSTOM)
        vm.onSickCustomChanged("")
        vm.onOpeningChanged("annual", "abc")
        vm.onOpeningChanged("credit", "-1x")
        vm.onPreview()
        vm.awaitIdle()

        assertNull(vm.state.value.preview)
        assertTrue(bridge.requests.isEmpty())
        val fields = vm.state.value.fieldErrors
        assertEquals("Choose the first pay period start date.", fields["start"])
        assertEquals(SetupRateErrors.INVALID, fields["annual"])
        assertEquals(SetupRateErrors.INVALID, fields["sick"])
        assertEquals("Enter valid nonnegative hours.", fields["hours:annual"])
        assertEquals("Enter valid nonnegative hours.", fields["hours:credit"])
        // Editing a field clears its highlight and the banner.
        vm.onStartChanged("2027-01-10")
        assertNull(vm.state.value.fieldErrors["start"])
        // A later successful preview clears everything.
        vm.onOpeningChanged("annual", "100")
        vm.onOpeningChanged("credit", "")
        vm.onAnnualRateSelected(AccrualRateChoice.CUSTOM)
        vm.onAnnualCustomChanged("1.25")
        vm.onSickRateSelected(AccrualRateChoice.FOUR)
        vm.onPreview()
        vm.awaitIdle()
        assertTrue(vm.state.value.fieldErrors.isEmpty())
        assertNull(vm.state.value.error)
        assertEquals(SetupStep.REVIEW, vm.state.value.step)
    }

    @Test
    fun editingTheScheduleClearsTheOpmNote() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val vm = viewModel(coordinator, FakeCreation())
        vm.begin({ proposal().copy(opmDefaults = true) }, resumeDate = null)
        assertEquals(SetupOpmSource.STANDARD, vm.state.value.opmSource)

        vm.onStartChanged("2027-01-12")
        assertEquals(SetupOpmSource.NONE, vm.state.value.opmSource)

        vm.begin({ proposal().copy(opmDefaults = true) }, resumeDate = null)
        assertEquals(SetupOpmSource.STANDARD, vm.state.value.opmSource)
        vm.onPayPeriodsChanged(27)
        assertEquals(SetupOpmSource.NONE, vm.state.value.opmSource)
    }

    @Test
    fun opmFetchPrefillsTheScheduleAndSwitchesTheNote() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val vm = SetupViewModel(
            creation = FakeCreation(),
            store = coordinator,
            timeSource = TimeSource.fixed("2026-01-16"),
            providedScope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
            opmLookup = {
                com.westmouthbay.useorlose.core.PublishedLeaveYearSchedule(
                    LocalDate.of(2026, 1, 11),
                    26,
                )
            },
        )
        vm.begin(
            { proposal().copy(year = 2026, leaveYearStart = "2026-01-11", payPeriods = 26, opmDefaults = true) },
            resumeDate = null,
        )
        vm.awaitIdle()

        assertEquals("2026-01-11", vm.state.value.leaveYearStart)
        assertEquals(26, vm.state.value.payPeriods)
        assertEquals(SetupOpmSource.FETCHED, vm.state.value.opmSource)
    }

    @Test
    fun opmFetchCarriesThePythonComputedCount() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val vm = SetupViewModel(
            creation = FakeCreation(),
            store = coordinator,
            timeSource = TimeSource.fixed("2026-01-16"),
            providedScope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
            opmLookup = {
                // The published count rides with the date; the phone never
                // recomputes the grid itself.
                com.westmouthbay.useorlose.core.PublishedLeaveYearSchedule(
                    LocalDate.of(2026, 1, 4),
                    27,
                )
            },
        )
        vm.begin(
            { proposal().copy(year = 2026, leaveYearStart = "2026-01-11", payPeriods = 26, opmDefaults = true) },
            resumeDate = null,
        )
        vm.awaitIdle()

        assertEquals("2026-01-04", vm.state.value.leaveYearStart)
        assertEquals(27, vm.state.value.payPeriods)
        assertEquals(SetupOpmSource.FETCHED, vm.state.value.opmSource)
    }

    @Test
    fun opmFetchFailureKeepsTheLocalStandardDefaults() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val vm = SetupViewModel(
            creation = FakeCreation(),
            store = coordinator,
            timeSource = TimeSource.fixed("2026-01-16"),
            providedScope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
            opmLookup = { null },
        )
        vm.begin({ proposal().copy(opmDefaults = true) }, resumeDate = null)
        vm.awaitIdle()

        // The proposal's locally computed standard calendar stands.
        assertEquals("2027-01-10", vm.state.value.leaveYearStart)
        assertEquals(SetupOpmSource.STANDARD, vm.state.value.opmSource)
    }

    @Test
    fun anEditMadeWhileTheFetchIsInFlightDiscardsTheResult() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val gate = CompletableDeferred<com.westmouthbay.useorlose.core.PublishedLeaveYearSchedule?>()
        val vm = SetupViewModel(
            creation = FakeCreation(),
            store = coordinator,
            timeSource = TimeSource.fixed("2026-01-16"),
            providedScope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
            opmLookup = { gate.await() },
        )
        vm.begin({ proposal().copy(opmDefaults = true) }, resumeDate = null)
        // The lookup is suspended; the user edits the schedule first.
        vm.onStartChanged("2027-01-12")
        gate.complete(
            com.westmouthbay.useorlose.core.PublishedLeaveYearSchedule(
                LocalDate.of(2026, 1, 11),
                26,
            ),
        )
        vm.awaitIdle()

        assertEquals("2027-01-12", vm.state.value.leaveYearStart)
        assertEquals(SetupOpmSource.NONE, vm.state.value.opmSource)
    }

    @Test
    fun unfilledProposalDoesNotOfferAConfirmationPath() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val bridge = FakeCreation()
        val vm = viewModel(coordinator, bridge)
        // The shared defaults could not load: start, count and rates are
        // unfilled and no Kotlin default is substituted.
        vm.begin(
            { proposal().copy(leaveYearStart = "", payPeriods = null, annualAccrual = "", sickAccrual = "") },
            resumeDate = null,
        )
        vm.onChooseStartOfYear()
        vm.onPreview()
        vm.awaitIdle()

        // Every unfilled field is highlighted and nothing was requested. The
        // unselected rates carry their own choose-rate messages (I277).
        assertEquals(setOf("start", "payPeriods", "annual", "sick"), vm.state.value.fieldErrors.keys)
        assertEquals(SetupRateErrors.CHOOSE_ANNUAL, vm.state.value.fieldErrors["annual"])
        assertEquals(SetupRateErrors.CHOOSE_SICK, vm.state.value.fieldErrors["sick"])
        assertTrue(bridge.requests.isEmpty())
        assertNull(vm.state.value.preview)

        // The user can fill the form manually and proceed.
        vm.onStartChanged("2027-01-10")
        vm.onPayPeriodsChanged(26)
        vm.onAnnualRateSelected(AccrualRateChoice.CUSTOM)
        vm.onAnnualCustomChanged("1.25")
        vm.onSickRateSelected(AccrualRateChoice.FOUR)
        vm.onPreview()
        vm.awaitIdle()

        assertEquals("manual", bridge.requests.last().first)
        assertTrue(vm.state.value.fieldErrors.isEmpty())
        assertEquals(1.25, vm.state.value.preview?.annualAccrual ?: 0.0, 0.0)
    }

    @Test
    fun todayMidnightRolloverRePreviewsAsToday() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val bridge = FakeCreation()
        var today = "2026-02-10"
        val vm = SetupViewModel(
            creation = bridge,
            store = coordinator,
            timeSource = TimeSource { LocalDate.parse(today) },
            providedScope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
        )
        vm.begin({ proposal() }, resumeDate = null)
        vm.onChooseToday()
        vm.onTargetChanged("annual", "80")
        vm.onPreview()
        vm.awaitIdle()
        assertEquals("today", bridge.requests.last().first)

        today = "2026-02-11"
        vm.onConfirm()
        vm.awaitIdle()

        assertTrue(vm.state.value.stale)
        // The rollover re-preview keeps the Today kind and its targets.
        assertEquals("today", bridge.requests.last().first)
    }

    @Test
    fun reEnteringSetupAfterPublishStartsClean() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val bridge = FakeCreation().apply { includeConfig = true }
        val vm = viewModel(coordinator, bridge)
        vm.begin({ proposal() }, resumeDate = null)
        vm.onChooseStartOfYear()
        vm.onPreview()
        vm.awaitIdle()
        vm.onConfirm()
        vm.awaitIdle()
        assertTrue(vm.state.value.published)

        vm.begin({ proposal() }, resumeDate = null)
        val state = vm.state.value
        assertFalse(state.published)
        assertEquals(SetupStep.METHOD, state.step)
        assertNull(state.preview)
    }

    @Test
    fun staleDefaultsResponseAfterANewerBeginChangesNothing() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val gate = CompletableDeferred<Unit>()
        val vm = viewModel(coordinator, FakeCreation())
        vm.begin({ gate.await(); proposal() }, resumeDate = null)
        // The first load is suspended; a newer begin supersedes it.
        vm.begin({ proposal().copy(leaveYearStart = "2027-01-12") }, resumeDate = null)
        gate.complete(Unit)
        vm.awaitIdle()

        // The stale result never touched state: the newer proposal stands.
        assertEquals("2027-01-12", vm.state.value.leaveYearStart)
    }

    @Test
    fun userEditsMadeDuringTheLoadSurviveTheLateResult() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val gate = CompletableDeferred<Unit>()
        val vm = viewModel(coordinator, FakeCreation())
        vm.begin({ gate.await(); proposal() }, resumeDate = null)
        // The load is suspended; the user's edit supersedes it.
        vm.onStartChanged("2027-01-12")
        gate.complete(Unit)
        vm.awaitIdle()

        // The late defaults never overwrite the edit.
        assertEquals("2027-01-12", vm.state.value.leaveYearStart)
        assertEquals(SetupOpmSource.NONE, vm.state.value.opmSource)
        assertFalse(vm.state.value.defaultsLoading)
    }

    @Test
    fun defaultsArrivingAfterBackChangeNothing() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val gate = CompletableDeferred<Unit>()
        val vm = viewModel(coordinator, FakeCreation())
        vm.begin({ gate.await(); proposal() }, resumeDate = null)
        // Back/cancel while the load is in flight.
        vm.onCancel()
        gate.complete(Unit)
        vm.awaitIdle()

        // The cancelled session's defaults never publish.
        val state = vm.state.value
        assertEquals("", state.year)
        assertEquals("", state.leaveYearStart)
        assertNull(state.payPeriods)
        assertFalse(state.defaultsLoading)
    }

    @Test
    fun beginResetsThePublishedFlagSynchronously() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val bridge = FakeCreation().apply { includeConfig = true }
        val vm = viewModel(coordinator, bridge)
        vm.begin({ proposal() }, resumeDate = null)
        vm.onChooseStartOfYear()
        vm.onPreview()
        vm.awaitIdle()
        vm.onConfirm()
        vm.awaitIdle()
        assertTrue(vm.state.value.published)

        // Re-entry: the reset is synchronous, so a stale published flag can
        // never render or re-fire the completion effect before the load.
        val gate = CompletableDeferred<Unit>()
        vm.begin({ gate.await(); proposal() }, resumeDate = null, entryToken = "second")
        assertFalse(vm.state.value.published)
        assertTrue(vm.state.value.defaultsLoading)
        assertEquals("", vm.state.value.leaveYearStart)
        gate.complete(Unit)
        vm.awaitIdle()
        assertEquals("2027-01-10", vm.state.value.leaveYearStart)
        assertFalse(vm.state.value.defaultsLoading)
    }

    @Test
    fun sessionGateRejectsThePreviousEntrysState() {
        // A previous session's REVIEW-with-published state must never be
        // classified as current for a different back-stack entry, so the
        // screen's first frame renders loading instead of stale content and
        // the completion effect never fires (I219-REV-01).
        val stale = SetupUiState(step = SetupStep.REVIEW, published = true, entryToken = "old-entry")
        assertFalse(stale.isCurrentEntry("new-entry"))
        assertTrue(stale.isCurrentEntry("old-entry"))
        // An unbound state is never current for a real entry.
        assertFalse(SetupUiState().isCurrentEntry("new-entry"))
    }

    @Test
    fun aCancelledDefaultsLoadNeverPublishes() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val scope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob())
        val vm = SetupViewModel(
            creation = FakeCreation(),
            store = coordinator,
            timeSource = TimeSource.fixed("2026-01-16"),
            providedScope = scope,
        )
        val gate = CompletableDeferred<Unit>()
        vm.begin({ gate.await(); proposal() }, resumeDate = null, entryToken = "entry-1")
        // Leaving the screen cancels the load; the cancellation must
        // propagate through the load wrapper and never publish a proposal.
        scope.cancel()
        gate.complete(Unit)
        withTimeout(5_000) { vm.awaitIdle() }

        // The state is exactly the loading reset; nothing applied.
        val state = vm.state.value
        assertEquals("", state.leaveYearStart)
        assertTrue(state.defaultsLoading)
    }

    @Test
    fun sameYearRateEditKeepsThePendingDraftOnAFreshStore() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val vm = viewModel(coordinator, FakeCreation())
        vm.begin({ proposal() }, resumeDate = null)
        // The metadata probe is in flight; a same-year draft edit bumps the
        // proposal token only and must not drop the pending read or the
        // draft's selections (I219-REV-05).
        vm.onSickRateSelected(AccrualRateChoice.CUSTOM)
        vm.onSickCustomChanged("3.5")
        vm.awaitIdle()

        assertNull(vm.state.value.carryoverSourceYear)
        assertEquals(AccrualRateChoice.CUSTOM, vm.state.value.sickRate)
        assertEquals("3.5", vm.state.value.sickCustom)
    }

    @Test
    fun sameYearEditKeepsThePendingCarryoverReadOnAnExistingStore() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val existing = StoreCandidate()
        existing.put("config.json", "{\"schema_version\":1,\"defaults\":{}}")
        existing.put("leave_years/2026.json", testLedger(2026, "2026-01-11"))
        assertTrue(runBlocking { coordinator.publish(existing, null, "base") } is PublishResult.Published)

        val vm = viewModel(coordinator, FakeCreation())
        vm.begin({ proposal() }, resumeDate = null)
        vm.onAnnualRateSelected(AccrualRateChoice.SIX)
        vm.awaitIdle()

        // The carryover choice and the rate selection survive the edit.
        assertEquals(2026, vm.state.value.carryoverSourceYear)
        assertEquals(AccrualRateChoice.SIX, vm.state.value.annualRate)
    }

    @Test
    fun recoverableStoreBlocksPublishAndPreservesTheGenerations() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        // Publish a valid generation, then corrupt the pointer.
        val existing = StoreCandidate()
        existing.put("config.json", "{\"schema_version\":1,\"defaults\":{}}")
        existing.put("leave_years/2026.json", testLedger(2026, "2026-01-11"))
        assertTrue(
            runBlocking { coordinator.publish(existing, null, "base") } is PublishResult.Published,
        )
        val pointer = File(root, "active.json")
        pointer.writeText("{ not json")

        val bridge = FakeCreation()
        val vm = viewModel(coordinator, bridge)
        vm.begin({ proposal() }, resumeDate = null)
        vm.onChooseStartOfYear()
        vm.onPreview()
        vm.awaitIdle()
        vm.onConfirm()
        vm.awaitIdle()

        assertEquals("STORE_UNAVAILABLE", vm.state.value.error?.code)
        assertFalse(vm.state.value.published)
        // The complete recoverable generation survives.
        assertTrue(File(root, "generations").exists())
        assertTrue(File(root, "generations").listFiles()?.isNotEmpty() == true)
    }

    @Test
    fun presetSelectionsSubmitExactNumbersAndIgnoreHiddenCustomText() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val bridge = FakeCreation()
        var captured: ManualCreateRequest? = null
        bridge.beforeManual = { captured = it }
        val vm = viewModel(coordinator, bridge)
        vm.begin({ proposal() }, resumeDate = null)
        vm.awaitIdle()

        // The fresh proposal (6/4) maps to the matching presets.
        assertEquals(AccrualRateChoice.CUSTOM, vm.state.value.annualRate)
        assertEquals(AccrualRateChoice.FOUR, vm.state.value.sickRate)

        // A hidden invalid Custom text never blocks or leaks into a preset.
        vm.onAnnualRateSelected(AccrualRateChoice.CUSTOM)
        vm.onAnnualCustomChanged("not a number")
        vm.onAnnualRateSelected(AccrualRateChoice.SIX)
        vm.onSickRateSelected(AccrualRateChoice.FOUR)

        vm.onChooseStartOfYear()
        vm.onPreview()
        vm.awaitIdle()
        assertEquals(6.0, captured?.annualAccrual ?: 0.0, 0.0)
        assertEquals(4.0, captured?.sickAccrual ?: 0.0, 0.0)
        assertEquals(SetupStep.REVIEW, vm.state.value.step)

        // Switching preset -> Custom -> preset keeps the draft's Custom text.
        vm.onBackToMethod()
        vm.onAnnualRateSelected(AccrualRateChoice.EIGHT)
        vm.onChooseStartOfYear()
        vm.onPreview()
        vm.awaitIdle()
        assertEquals(8.0, captured?.annualAccrual ?: 0.0, 0.0)
        assertEquals(4.0, captured?.sickAccrual ?: 0.0, 0.0)
    }

    @Test
    fun savedNonPresetValueStaysCustomAndNeverBecomesSix() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val bridge = FakeCreation()
        var captured: ManualCreateRequest? = null
        bridge.beforeManual = { captured = it }
        val vm = viewModel(coordinator, bridge)
        // 5.9999 is not six: it must stay a Custom value with its exact text.
        vm.begin(
            { proposal().copy(annualAccrual = "5.9999", sickAccrual = "4") },
            resumeDate = null,
        )
        vm.awaitIdle()
        assertEquals(AccrualRateChoice.CUSTOM, vm.state.value.annualRate)
        assertEquals("5.9999", vm.state.value.annualCustom)
        assertEquals(AccrualRateChoice.FOUR, vm.state.value.sickRate)

        vm.onChooseStartOfYear()
        vm.onPreview()
        vm.awaitIdle()
        assertEquals(5.9999, captured?.annualAccrual ?: 0.0, 0.0)
        assertEquals(SetupStep.REVIEW, vm.state.value.step)
    }

    @Test
    fun savedSickSixOrEightStaysCustomWithItsExactText() = runBlocking {
        // The sick menu only offers 4 and Custom: a saved sick 6 or 8 must
        // never select a preset the user cannot re-pick (I277-REV-04).
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val bridge = FakeCreation()
        var captured: ManualCreateRequest? = null
        bridge.beforeManual = { captured = it }
        val vm = viewModel(coordinator, bridge)
        vm.begin(
            { proposal().copy(annualAccrual = "6", sickAccrual = "6") },
            resumeDate = null,
        )
        vm.awaitIdle()
        // Annual 6 is a real annual preset; sick 6 is Custom with its text.
        assertEquals(AccrualRateChoice.SIX, vm.state.value.annualRate)
        assertEquals(AccrualRateChoice.CUSTOM, vm.state.value.sickRate)
        assertEquals("6", vm.state.value.sickCustom)

        vm.onChooseStartOfYear()
        vm.onPreview()
        vm.awaitIdle()
        assertEquals(6.0, captured?.sickAccrual ?: 0.0, 0.0)

        // A saved sick 8 behaves the same way.
        val vm2 = viewModel(StoreCoordinator(tmp.newFolder("store2")), FakeCreation())
        vm2.begin({ proposal().copy(sickAccrual = "8") }, resumeDate = null)
        vm2.awaitIdle()
        assertEquals(AccrualRateChoice.CUSTOM, vm2.state.value.sickRate)
        assertEquals("8", vm2.state.value.sickCustom)
    }

    @Test
    fun zeroAndFractionCustomRatesAreAccepted() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val bridge = FakeCreation()
        var captured: ManualCreateRequest? = null
        bridge.beforeManual = { captured = it }
        val vm = viewModel(coordinator, bridge)
        vm.begin({ proposal() }, resumeDate = null)
        vm.onAnnualRateSelected(AccrualRateChoice.CUSTOM)
        vm.onAnnualCustomChanged("0")
        vm.onSickRateSelected(AccrualRateChoice.CUSTOM)
        vm.onSickCustomChanged("0.5")
        vm.onChooseStartOfYear()
        vm.onPreview()
        vm.awaitIdle()

        assertEquals(SetupStep.REVIEW, vm.state.value.step)
        assertEquals(0.0, captured?.annualAccrual ?: 1.0, 0.0)
        assertEquals(0.5, captured?.sickAccrual ?: 0.0, 0.0)
    }

    @Test
    fun invalidCustomRatesAreRefusedBeforeTheBridge() = runBlocking {
        for (text in listOf("", "  ", "six", "-1", "NaN", "Infinity", "-Infinity", "1e999")) {
            val root = tmp.newFolder("store-$text")
            val coordinator = StoreCoordinator(root)
            val bridge = FakeCreation()
            val vm = viewModel(coordinator, bridge)
            vm.begin({ proposal() }, resumeDate = null)
            vm.onAnnualRateSelected(AccrualRateChoice.CUSTOM)
            vm.onAnnualCustomChanged(text)
            vm.onChooseStartOfYear()
            vm.onPreview()
            vm.awaitIdle()

            assertNull("$text must not preview", vm.state.value.preview)
            assertEquals(SetupRateErrors.INVALID, vm.state.value.fieldErrors["annual"])
            assertTrue(bridge.requests.isEmpty())
        }
    }

    @Test
    fun unselectedRatesAreRefusedWithTheirFieldMessages() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val bridge = FakeCreation()
        val vm = viewModel(coordinator, bridge)
        vm.begin(
            { proposal().copy(annualAccrual = "", sickAccrual = "") },
            resumeDate = null,
        )
        vm.onChooseStartOfYear()
        vm.onPreview()
        vm.awaitIdle()

        assertNull(vm.state.value.preview)
        assertEquals(SetupRateErrors.CHOOSE_ANNUAL, vm.state.value.fieldErrors["annual"])
        assertEquals(SetupRateErrors.CHOOSE_SICK, vm.state.value.fieldErrors["sick"])
        assertTrue(bridge.requests.isEmpty())
    }

    @Test
    fun oneDraftCarriesTheSelectionsAcrossStepsAndBack() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val vm = viewModel(coordinator, FakeCreation())
        vm.begin({ proposal() }, resumeDate = null)
        vm.onAnnualRateSelected(AccrualRateChoice.EIGHT)
        vm.onSickRateSelected(AccrualRateChoice.FOUR)

        // Start form keeps the same draft's selections.
        vm.onChooseStartOfYear()
        assertEquals(AccrualRateChoice.EIGHT, vm.state.value.annualRate)
        assertEquals(AccrualRateChoice.FOUR, vm.state.value.sickRate)

        // Back to the method step and into Today: still the one draft.
        vm.onBackToMethod()
        vm.onChooseToday()
        assertEquals(AccrualRateChoice.EIGHT, vm.state.value.annualRate)
        assertEquals(AccrualRateChoice.FOUR, vm.state.value.sickRate)
    }

    @Test
    fun existingStoreKeepsItsConfigAndTheRateSelectionsFlowIntoTheRequest() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = StoreCoordinator(root)
        val existing = StoreCandidate()
        existing.put("config.json", "{\"schema_version\":1,\"defaults\":{}}")
        existing.put("leave_years/2026.json", testLedger(2026, "2026-01-11"))
        assertTrue(runBlocking { coordinator.publish(existing, null, "base") } is PublishResult.Published)

        val bridge = FakeCreation()
        var captured: ManualCreateRequest? = null
        bridge.beforeManual = { captured = it }
        val vm = viewModel(coordinator, bridge)
        vm.begin({ proposal() }, resumeDate = null)
        vm.awaitIdle()

        // The saved config governs an existing store: the request carries it
        // through unchanged and the selection drives the new year's rates.
        assertEquals(2026, vm.state.value.carryoverSourceYear)
        vm.onChooseStartOfYear()
        vm.onPreview()
        vm.awaitIdle()
        assertNotNull(captured?.configJson)
        assertEquals(1.25, captured?.annualAccrual ?: 0.0, 0.0)
        assertEquals(4.0, captured?.sickAccrual ?: 0.0, 0.0)
    }
}
