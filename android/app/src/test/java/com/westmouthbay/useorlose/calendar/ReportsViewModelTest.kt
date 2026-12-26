package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.CoreRead
import com.westmouthbay.useorlose.core.DatedBalanceRequest
import com.westmouthbay.useorlose.core.DateRequest
import com.westmouthbay.useorlose.core.ReportTotals
import com.westmouthbay.useorlose.core.ReportsResult
import com.westmouthbay.useorlose.core.SummaryRow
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
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.time.LocalDate

/**
 * CORE-001: the Summary headline is leave taken through today.
 *
 * [ReportsViewModel.loadSummary] publishes the shared labeled rows, clears
 * the prior headline the moment a new load starts, and never lets a
 * superseded or wrong-year response overwrite the current selection. A
 * response without Summary rows parses as empty, which the screen renders
 * as Unavailable — never a derived fallback with different semantics.
 */
class ReportsViewModelTest {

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
            coordinator.publish(candidate, expectedBase = null, fingerprint = "reports-vm-test")
        }
        assertTrue("fixture rejected: $published", published is com.westmouthbay.useorlose.storage.PublishResult.Published)
        return coordinator
    }

    private fun reportsResult(
        year: Int = 2026,
        hours: List<Double> = listOf(10.0, 7.0, 17.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
    ): ReportsResult = ReportsResult(
        year = year,
        start = LocalDate.parse("2026-01-11"),
        end = LocalDate.parse("2027-01-09"),
        categories = emptyMap(),
        months = emptyMap(),
        days = emptyMap(),
        totals = ReportTotals(0.0, 0.0, 0.0, 0.0),
        summaryRows = SummaryRows.SAMPLE_KEYS.mapIndexed { index, key ->
            SummaryRow(
                key = key,
                label = SummaryRows.SAMPLE_LABELS[index],
                hours = hours[index],
                startDate = LocalDate.parse("2026-01-11"),
                endDate = LocalDate.parse("2027-01-09"),
                basis = "basis text for $key",
            )
        },
        warnings = emptyList(),
    )

    private class FakeBridge : CoreRead {
        var onReports: (suspend (StorageSnapshot, Int, LocalDate) -> ReportsResult)? = null

        override suspend fun reports(
            snapshot: StorageSnapshot,
            year: Int,
            localDate: LocalDate,
        ): ReportsResult {
            val handler = onReports
            return if (handler != null) handler(snapshot, year, localDate) else error("unused")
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
        ) = error("unused")

        override suspend fun expirations(
            snapshot: StorageSnapshot,
            year: Int,
            asOf: LocalDate,
            localDate: LocalDate,
        ) = error("unused")

        override suspend fun balanceSeries(
            snapshot: StorageSnapshot,
            year: Int,
            category: String,
            localDate: LocalDate,
        ) = error("unused")

        override suspend fun validate(snapshot: StorageSnapshot) = error("unused")

        override suspend fun exportBackup(
            snapshot: StorageSnapshot,
            exportedAt: String,
            sourceLabel: String,
            localDate: LocalDate,
        ) = error("unused")

        override suspend fun monthReport(
            snapshot: StorageSnapshot,
            year: Int,
            month: Int,
            localDate: LocalDate,
        ) = error("unused")

        override suspend fun yearOverYear(
            snapshot: StorageSnapshot,
            month: Int,
            day: Int,
            category: String,
            localDate: LocalDate,
        ) = error("unused")

        override suspend fun cumulativeUsage(
            snapshot: StorageSnapshot,
            year: Int,
            categories: List<String>,
            localDate: LocalDate,
        ) = error("unused")

        override suspend fun parental(
            snapshot: StorageSnapshot,
            year: Int,
            asOf: LocalDate,
            localDate: LocalDate,
        ) = error("unused")

        override suspend fun yearEndBalance(
            snapshot: StorageSnapshot,
            asOf: LocalDate,
            year: Int,
            localDate: LocalDate,
        ) = error("unused")

        override suspend fun reportResult(
            snapshot: StorageSnapshot,
            request: org.json.JSONObject,
            localDate: LocalDate,
        ) = error("unused")

        override suspend fun renderArtifact(request: org.json.JSONObject) = error("unused")

        override suspend fun renderHitRegions(request: org.json.JSONObject) = error("unused")

        override suspend fun categoryLabels(): List<com.westmouthbay.useorlose.core.CategoryLabel>? = null
    }

    private fun viewModel(store: StoreCoordinator, bridge: FakeBridge): ReportsViewModel =
        ReportsViewModel(
            bridge = bridge,
            store = store,
            providedScope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
        )

    /**
     * Wait for a state condition, bounded so a regression fails in seconds
     * instead of hanging the suite forever. Never used while a load is
     * intentionally suspended on a gate (that would deadlock; see the
     * superseded-load tests).
     */
    private suspend fun waitFor(predicate: () -> Boolean) {
        withTimeout(30_000) {
            while (!predicate()) {
                delay(10)
            }
        }
    }

    @Test
    fun loadSummaryPublishesTheLabeledRowsInOrder() = runBlocking {
        val store = publishedStore()
        val bridge = FakeBridge()
        bridge.onReports = { _, _, _ -> reportsResult() }
        val vm = viewModel(store, bridge)

        vm.loadSummary(2026, jan16)
        vm.awaitIdle()

        val state = vm.state.value
        val rows = checkNotNull(state.result).summaryRows
        assertEquals(SummaryRows.SAMPLE_KEYS, rows.map { it.key })
        assertEquals(
            listOf(10.0, 7.0, 17.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
            rows.map { it.hours },
        )
        assertEquals("Leave taken through today", rows[0].label)
        assertEquals("Scheduled after today", rows[1].label)
        assertEquals("Full leave year (includes scheduled leave)", rows[2].label)
        assertEquals("basis text for taken_through_today", rows[0].basis)
        assertTrue(!state.loading)
        assertNull(state.error)
    }

    @Test
    fun loadSummaryClearsThePriorHeadlineUntilTheMatchingResultArrives() = runBlocking {
        val store = publishedStore()
        val bridge = FakeBridge()
        val gate = CompletableDeferred<Unit>()
        var calls = 0
        bridge.onReports = { _, _, _ ->
            calls += 1
            if (calls == 1) reportsResult() else {
                gate.await()
                reportsResult()
            }
        }
        val vm = viewModel(store, bridge)

        vm.loadSummary(2026, jan16)
        waitFor { vm.state.value.result != null }
        assertEquals(2026, vm.state.value.result?.year)

        // A second load starts: the old headline is gone immediately, even
        // while the matching result is still in flight on the gate.
        vm.loadSummary(2026, jan16)
        assertNull(vm.state.value.result)
        assertTrue(vm.state.value.loading)

        gate.complete(Unit)
        waitFor { vm.state.value.result != null }
        assertEquals(2026, vm.state.value.result?.year)
        assertTrue(!vm.state.value.loading)
    }

    @Test
    fun aSupersededLoadNeverPublishesItsStaleResult() = runBlocking {
        val store = publishedStore()
        val bridge = FakeBridge()
        val gate = CompletableDeferred<Unit>()
        var calls = 0
        bridge.onReports = { _, _, _ ->
            calls += 1
            if (calls == 1) {
                gate.await()
                reportsResult(year = 2025, hours = List(9) { 1.0 })
            } else {
                reportsResult()
            }
        }
        val vm = viewModel(store, bridge)

        // The first load suspends on the gate; the second load completes
        // first and becomes the current headline.
        vm.loadSummary(2026, jan16)
        vm.loadSummary(2026, jan16)
        waitFor { vm.state.value.result != null }
        assertEquals(2026, vm.state.value.result?.year)

        // The first (stale) load finishes last: it must never publish.
        gate.complete(Unit)
        vm.awaitIdle()
        val rows = checkNotNull(vm.state.value.result).summaryRows
        assertEquals(2026, vm.state.value.result?.year)
        assertEquals(10.0, rows[0].hours, 0.0)
    }

    @Test
    fun aResponseForAnotherYearIsNotAMatchingResult() = runBlocking {
        val store = publishedStore()
        val bridge = FakeBridge()
        bridge.onReports = { _, _, _ -> reportsResult(year = 2025) }
        val vm = viewModel(store, bridge)

        vm.loadSummary(2026, jan16)
        vm.awaitIdle()

        assertNull(vm.state.value.result)
        assertNull(vm.state.value.error)
        assertTrue(!vm.state.value.loading)
    }

    @Test
    fun beginLoadsTheAvailableYearsFromTheStore() = runBlocking {
        val store = publishedStore()
        val bridge = FakeBridge()
        val vm = viewModel(store, bridge)

        vm.begin(2026, jan16)
        vm.awaitIdle()

        assertEquals(listOf(2026), vm.state.value.years)
        assertEquals(2026, vm.state.value.selectedYear)
    }
}

/** The pinned labeled contract the view model must preserve verbatim. */
private object SummaryRows {
    val SAMPLE_KEYS = listOf(
        "taken_through_today",
        "future_scheduled",
        "full_leave_year",
        "comp_used",
        "travel_comp_used",
        "religious_comp_used",
        "credit_used",
        "credit_earned",
        "overtime_worked",
    )
    val SAMPLE_LABELS = listOf(
        "Leave taken through today",
        "Scheduled after today",
        "Full leave year (includes scheduled leave)",
        "Comp used",
        "Travel comp used",
        "Religious comp used",
        "Credit used",
        "Credit earned",
        "Overtime worked",
    )
}
