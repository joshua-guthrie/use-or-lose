package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.CoreRead
import com.westmouthbay.useorlose.core.DatedBalanceRequest
import com.westmouthbay.useorlose.core.DateRequest
import com.westmouthbay.useorlose.core.ParentalResult
import com.westmouthbay.useorlose.core.ParentalWarning
import com.westmouthbay.useorlose.core.TimeSource
import com.westmouthbay.useorlose.storage.StorageSnapshot
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.time.LocalDate

/**
 * H-5 / ACCT-003: the parental detail view model.
 *
 * The injected device day (from [TimeSource]) is captured once per
 * [ParentalViewModel.begin] and passed to the bridge as the local date,
 * never the selected viewing date. A typed failure clears any earlier
 * result, and a superseded selection can never publish its stale result.
 */
class ParentalViewModelTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private val jan16: LocalDate = LocalDate.parse("2026-01-16")

    private val fixtureNames = listOf(
        "config.json",
        "leave_years/2026.json",
        "holiday_cache/federal_holidays_2026.json",
    )

    private fun resource(name: String): String =
        checkNotNull(javaClass.classLoader?.getResource(name)) { "missing resource $name" }
            .readText(Charsets.UTF_8)

    private fun publishedStore(): StoreCoordinator {
        val root: File = tmp.newFolder()
        val coordinator = StoreCoordinator(root)
        val candidate = StoreCandidate()
        for (name in fixtureNames) {
            candidate.put(name, resource(name))
        }
        val published = runBlocking {
            coordinator.publish(candidate, expectedBase = null, fingerprint = "parental-vm-test")
        }
        assertTrue("fixture rejected: $published", published is com.westmouthbay.useorlose.storage.PublishResult.Published)
        return coordinator
    }

    private fun result(year: Int = 2026, available: Double? = 464.0): ParentalResult =
        ParentalResult(
            year = year,
            pplAvailableHours = available,
            pplUsableHours = available,
            windows = emptyList(),
            fmlaRemainingHours = 312.0,
            physicalAbsenceHours = 16.0,
            derivedHours = 16.0,
            coverage = "complete",
            historyStatus = "complete",
            historyCompleteFrom = "2026-01-11",
            scheduleStatus = "recorded",
            confirmedPeriod = null,
            contributions = emptyList(),
            scheduledContributions = emptyList(),
            warnings = listOf(ParentalWarning("INCOMPLETE_FMLA_HISTORY", "core text")),
        )

    private class FakeBridge : CoreRead {
        var onParental: (suspend (StorageSnapshot, Int, LocalDate, LocalDate) -> ParentalResult)? = null
        var parentalCalls = mutableListOf<Triple<Int, LocalDate, LocalDate>>()

        override suspend fun parental(
            snapshot: StorageSnapshot,
            year: Int,
            asOf: LocalDate,
            localDate: LocalDate,
        ): ParentalResult {
            parentalCalls.add(Triple(year, asOf, localDate))
            val handler = onParental
            return if (handler != null) {
                handler(snapshot, year, asOf, localDate)
            } else {
                error("unused")
            }
        }

        override suspend fun datedBalance(
            snapshot: StorageSnapshot,
            request: DatedBalanceRequest,
            localDate: LocalDate,
        ) = error("unused")

        override suspend fun monthView(
            snapshot: StorageSnapshot,
            request: com.westmouthbay.useorlose.core.MonthViewRequest,
            localDate: LocalDate,
        ) = error("unused")

        override suspend fun payPeriod(
            snapshot: StorageSnapshot,
            request: DateRequest,
            localDate: LocalDate,
        ) = error("unused")

        override suspend fun dayActivity(
            snapshot: StorageSnapshot,
            request: DateRequest,
            localDate: LocalDate,
        ) = error("unused")

        override suspend fun history(
            snapshot: StorageSnapshot,
            start: LocalDate,
            end: LocalDate,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.HistoryResult =
            com.westmouthbay.useorlose.core.HistoryResult(start, end, emptyList())

        override suspend fun expirations(
            snapshot: StorageSnapshot,
            year: Int,
            asOf: LocalDate,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.ExpirationsResult =
            com.westmouthbay.useorlose.core.ExpirationsResult(year, emptyList())

        override suspend fun balanceSeries(
            snapshot: StorageSnapshot,
            year: Int,
            category: String,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.BalanceSeriesResult =
            com.westmouthbay.useorlose.core.BalanceSeriesResult(year, category, emptyList())

        override suspend fun validate(
            snapshot: StorageSnapshot,
        ): com.westmouthbay.useorlose.core.ValidationResult =
            com.westmouthbay.useorlose.core.ValidationResult(emptyList())

        override suspend fun exportBackup(
            snapshot: StorageSnapshot,
            exportedAt: String,
            sourceLabel: String,
            localDate: LocalDate,
        ): String = "{}"

        override suspend fun monthReport(
            snapshot: StorageSnapshot,
            year: Int,
            month: Int,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.MonthReportResult =
            com.westmouthbay.useorlose.core.MonthReportResult(year, month, emptyList(), emptyMap())

        override suspend fun yearOverYear(
            snapshot: StorageSnapshot,
            month: Int,
            day: Int,
            category: String,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.YearOverYearResult =
            com.westmouthbay.useorlose.core.YearOverYearResult(month, day, category, emptyList())

        override suspend fun cumulativeUsage(
            snapshot: StorageSnapshot,
            year: Int,
            categories: List<String>,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.CumulativeUsageResult =
            com.westmouthbay.useorlose.core.CumulativeUsageResult(year, categories, emptyList())

        override suspend fun reports(
            snapshot: StorageSnapshot,
            year: Int,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.ReportsResult =
            com.westmouthbay.useorlose.core.ReportsResult(
                year, localDate, localDate.plusDays(1),
                emptyMap(), emptyMap(), emptyMap(),
                com.westmouthbay.useorlose.core.ReportTotals(0.0, 0.0, 0.0, 0.0),
                emptyList(),
                emptyList(),
            )

        override suspend fun yearEndBalance(
            snapshot: StorageSnapshot,
            asOf: LocalDate,
            year: Int,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.ScheduledYearEndResult =
            com.westmouthbay.useorlose.core.ScheduledYearEndResult(
                scenario = null, projectTo = null, balances = emptyMap(),
                useOrLose = null, parental = null, warnings = emptyList(),
            )

        override suspend fun reportResult(
            snapshot: StorageSnapshot,
            request: org.json.JSONObject,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.ReportResultEnvelope = error("unused")

        override suspend fun renderArtifact(request: org.json.JSONObject): com.westmouthbay.useorlose.core.RenderedArtifact =
            error("unused")

        override suspend fun renderHitRegions(request: org.json.JSONObject): com.westmouthbay.useorlose.core.RenderedHitRegions =
            com.westmouthbay.useorlose.core.RenderedHitRegions(emptyList())

        override suspend fun categoryLabels(): List<com.westmouthbay.useorlose.core.CategoryLabel>? = null
    }

    private fun viewModel(store: StoreCoordinator, bridge: FakeBridge, timeSource: TimeSource): ParentalViewModel =
        ParentalViewModel(
            bridge = bridge,
            store = store,
            timeSource = timeSource,
            providedScope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
        )

    @Test
    fun beginSendsTheInjectedDayNotTheSelectedDate() = runBlocking {
        val store = publishedStore()
        val bridge = FakeBridge()
        bridge.onParental = { _, _, _, _ -> result() }
        val vm = viewModel(store, bridge, TimeSource.fixed("2026-01-16"))

        vm.begin(year = 2026, asOf = LocalDate.parse("2026-01-30"))
        vm.awaitIdle()

        val call = bridge.parentalCalls.single()
        assertEquals(2026, call.first)
        assertEquals(LocalDate.parse("2026-01-30"), call.second) // the selected cutoff
        assertEquals(jan16, call.third) // the injected device day, not the selection
        assertEquals(464.0, vm.state.value.result?.pplAvailableHours)
    }

    @Test
    fun omittedSelectionUsesTheInjectedDay() = runBlocking {
        // The core defaults an omitted as_of to the injected day; the view
        // model keeps passing it explicitly so no wall clock can slip in.
        val store = publishedStore()
        val bridge = FakeBridge()
        bridge.onParental = { _, _, _, _ -> result() }
        val vm = viewModel(store, bridge, TimeSource.fixed("2026-01-16"))

        vm.begin(year = 2026, asOf = jan16)
        vm.awaitIdle()

        assertEquals(jan16, bridge.parentalCalls.single().third)
    }

    @Test
    fun typedFailureClearsAnEarlierResult() = runBlocking {
        val store = publishedStore()
        val bridge = FakeBridge()
        bridge.onParental = { _, _, _, _ -> result() }
        val vm = viewModel(store, bridge, TimeSource.fixed("2026-01-16"))

        vm.begin(year = 2026, asOf = jan16)
        vm.awaitIdle()
        assertNotNull(vm.state.value.result)

        bridge.onParental = { _, _, _, _ ->
            throw CoreError.Read("MISSING_SOURCE_YEAR", "leave_year", "Leave year 2026 is missing.")
        }
        vm.begin(year = 2027, asOf = jan16)
        vm.awaitIdle()

        // The old result is gone; the typed code drives the Unavailable text.
        assertNull(vm.state.value.result)
        val error = vm.state.value.error
        assertTrue(error is CoreError.Read)
        assertEquals("MISSING_SOURCE_YEAR", error?.code)
    }

    @Test
    fun aSupersededSelectionNeverPublishesItsStaleResult() = runBlocking {
        val store = publishedStore()
        val bridge = FakeBridge()
        val firstGate = CompletableDeferred<Unit>()
        var firstCall = true
        bridge.onParental = { _, year, _, localDate ->
            if (firstCall) {
                firstCall = false
                // The first load stays suspended on the gate; nothing in the
                // view model is allowed to wait for it.
                firstGate.await()
                result(year = 2026, available = 111.0)
            } else {
                result(year = 2027, available = 222.0)
            }
        }
        val vm = viewModel(store, bridge, TimeSource.fixed("2026-01-16"))

        vm.begin(year = 2026, asOf = jan16)
        // A new selection arrives while the first load is still in flight.
        vm.begin(year = 2027, asOf = jan16)

        // Wait only for the superseding selection to publish, bounded so a
        // regression fails this test in seconds instead of hanging the suite
        // forever. Only the second load can publish here: the first is still
        // suspended on the gate.
        withTimeout(30_000) {
            while (vm.state.value.result == null) {
                delay(10)
            }
        }
        assertEquals(222.0, vm.state.value.result?.pplAvailableHours)

        // Now release the old load: it completes late, and the view model
        // must discard its now out-of-date result.
        firstGate.complete(Unit)
        withTimeout(30_000) { vm.awaitIdle() }
        assertEquals(222.0, vm.state.value.result?.pplAvailableHours)
    }

    @Test
    fun beginCapturesTodayOnceBeforeAnySuspension() = runBlocking {
        val store = publishedStore()
        val bridge = FakeBridge()
        var todayIndex = 0
        val shifting = TimeSource {
            todayIndex += 1
            LocalDate.parse(if (todayIndex == 1) "2026-01-16" else "2026-02-16")
        }
        bridge.onParental = { _, _, _, _ -> result() }
        val vm = viewModel(store, bridge, shifting)

        vm.begin(year = 2026, asOf = jan16)
        vm.awaitIdle()

        // The date captured at the start of begin is the one the bridge saw,
        // even though later timeSource reads would return a different day.
        assertEquals(jan16, bridge.parentalCalls.single().third)
    }
}
