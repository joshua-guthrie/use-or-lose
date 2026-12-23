package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.CoreRead
import com.westmouthbay.useorlose.core.CumulativeUsageResult
import com.westmouthbay.useorlose.core.DatedBalanceResult
import com.westmouthbay.useorlose.core.ScheduledYearEndResult
import com.westmouthbay.useorlose.core.DayActivityResult
import com.westmouthbay.useorlose.core.ExpirationsResult
import com.westmouthbay.useorlose.core.HistoryResult
import com.westmouthbay.useorlose.core.MonthReportResult
import com.westmouthbay.useorlose.core.MonthViewResult
import com.westmouthbay.useorlose.core.ParentalResult
import com.westmouthbay.useorlose.core.PayPeriodDetailResult
import com.westmouthbay.useorlose.core.RenderedArtifact
import com.westmouthbay.useorlose.core.ReportResultEnvelope
import com.westmouthbay.useorlose.core.ReportsResult
import com.westmouthbay.useorlose.core.TimeSource
import com.westmouthbay.useorlose.core.ValidationResult
import com.westmouthbay.useorlose.core.YearOverYearResult
import com.westmouthbay.useorlose.core.YearOverYearRow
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
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.time.LocalDate

/**
 * T-REP-YOY-01 state pins: the seven approved comparison categories, the
 * request the screen's selectors map to, the entry default (always the
 * injected clock's today, issue #57), and the rule that the per-year
 * clamping is the server's - the view model forwards month/day unchanged and
 * keeps each row's server-computed date.
 */
class YearOverYearViewModelTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private val jan16 = LocalDate.parse("2026-01-16")

    private fun newViewModel(
        bridge: RecordingBridge,
        today: String = "2026-01-16",
    ): YearOverYearViewModel = YearOverYearViewModel(
        bridge,
        publishedStore(),
        timeSource = TimeSource.fixed(today),
        providedScope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
    )

    private class RecordingBridge : CoreRead {
        var lastMonth: Int? = null
        var lastDay: Int? = null
        var lastCategory: String? = null
        var lastLocalDate: LocalDate? = null
        var result: YearOverYearResult = YearOverYearResult(2, 29, "annual", emptyList())
        var failure: CoreError? = null

        override suspend fun yearOverYear(
            snapshot: StorageSnapshot,
            month: Int,
            day: Int,
            category: String,
            localDate: LocalDate,
        ): YearOverYearResult {
            lastMonth = month
            lastDay = day
            lastCategory = category
            lastLocalDate = localDate
            failure?.let { throw it }
            return result
        }

        override suspend fun datedBalance(
            snapshot: StorageSnapshot,
            request: com.westmouthbay.useorlose.core.DatedBalanceRequest,
            localDate: LocalDate,
        ): DatedBalanceResult = error("unused")

        override suspend fun monthView(
            snapshot: StorageSnapshot,
            request: com.westmouthbay.useorlose.core.MonthViewRequest,
            localDate: LocalDate,
        ): MonthViewResult = error("unused")

        override suspend fun payPeriod(
            snapshot: StorageSnapshot,
            request: com.westmouthbay.useorlose.core.DateRequest,
            localDate: LocalDate,
        ): PayPeriodDetailResult = error("unused")

        override suspend fun dayActivity(
            snapshot: StorageSnapshot,
            request: com.westmouthbay.useorlose.core.DateRequest,
            localDate: LocalDate,
        ): DayActivityResult = error("unused")

        override suspend fun history(
            snapshot: StorageSnapshot,
            start: LocalDate,
            end: LocalDate,
            localDate: LocalDate,
        ): HistoryResult = error("unused")

        override suspend fun expirations(
            snapshot: StorageSnapshot,
            year: Int,
            asOf: LocalDate,
            localDate: LocalDate,
        ): ExpirationsResult = error("unused")

        override suspend fun balanceSeries(
            snapshot: StorageSnapshot,
            year: Int,
            category: String,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.BalanceSeriesResult = error("unused")

        override suspend fun monthReport(
            snapshot: StorageSnapshot,
            year: Int,
            month: Int,
            localDate: LocalDate,
        ): MonthReportResult = error("unused")

        override suspend fun cumulativeUsage(
            snapshot: StorageSnapshot,
            year: Int,
            categories: List<String>,
            localDate: LocalDate,
        ): CumulativeUsageResult = error("unused")

        override suspend fun reports(
            snapshot: StorageSnapshot,
            year: Int,
            localDate: LocalDate,
        ): ReportsResult = error("unused")

        override suspend fun parental(
            snapshot: StorageSnapshot,
            year: Int,
            asOf: LocalDate,
            localDate: LocalDate,
        ): ParentalResult = error("unused")

        override suspend fun yearEndBalance(
            snapshot: StorageSnapshot,
            asOf: LocalDate,
            year: Int,
            localDate: LocalDate,
        ): ScheduledYearEndResult = error("unused")

        override suspend fun reportResult(
            snapshot: StorageSnapshot,
            request: JSONObject,
            localDate: LocalDate,
        ): ReportResultEnvelope = error("unused")

        override suspend fun renderArtifact(request: JSONObject): RenderedArtifact = error("unused")

        override suspend fun renderHitRegions(request: JSONObject): com.westmouthbay.useorlose.core.RenderedHitRegions =
            error("unused")

        override suspend fun categoryLabels(): List<com.westmouthbay.useorlose.core.CategoryLabel>? = null

        override suspend fun exportBackup(
            snapshot: StorageSnapshot,
            exportedAt: String,
            sourceLabel: String,
            localDate: LocalDate,
        ): String = error("unused")

        override suspend fun validate(
            snapshot: StorageSnapshot,
        ): ValidationResult = error("unused")
    }

    private val fixtureNames = listOf(
        "config.json",
        "leave_years/2026.json",
        "holiday_cache/federal_holidays_2026.json",
    )

    private fun resource(name: String): String =
        checkNotNull(javaClass.classLoader?.getResource(name)) { "missing resource $name" }
            .readText(Charsets.UTF_8)

    private fun publishedStore(): StoreCoordinator {
        val root = tmp.newFolder()
        val coordinator = StoreCoordinator(root)
        val candidate = StoreCandidate()
        for (name in fixtureNames) {
            candidate.put(name, resource(name))
        }
        val published = runBlocking { coordinator.publish(candidate, expectedBase = null, fingerprint = "yoy-vm") }
        assertTrue("fixture rejected: $published", published is PublishResult.Published)
        return coordinator
    }

    @Test
    fun sevenCategoriesAreTheApprovedComparisonSet() {
        assertEquals(
            listOf("annual", "sick", "overtime", "credit", "comp", "travel_comp", "time_off_award"),
            YOY_COMPARISON_CATEGORIES,
        )
    }

    @Test
    fun selectForwardsTheSelectorsUnchanged() = runBlocking {
        val bridge = RecordingBridge()
        bridge.result = YearOverYearResult(
            month = 2,
            day = 29,
            category = "travel_comp",
            rows = listOf(YearOverYearRow(2024, LocalDate.parse("2024-02-29"), 19.0)),
        )
        val vm = newViewModel(bridge)
        vm.select(month = 2, day = 29, category = "travel_comp", localDate = jan16)
        vm.awaitIdle()

        assertEquals(2, bridge.lastMonth)
        assertEquals(29, bridge.lastDay)
        assertEquals("travel_comp", bridge.lastCategory)
        assertEquals(jan16, bridge.lastLocalDate)
        val state = vm.state.value
        assertNull(state.error)
        assertNotNull(state.result)
        assertEquals("travel_comp", state.result?.category)
    }

    @Test
    fun entryLoadDefaultsToTheInjectedClockToday() = runBlocking {
        val bridge = RecordingBridge()
        val vm = newViewModel(bridge, today = "2026-01-16")
        // The navigation host still passes the old Feb 29 entry defaults;
        // the screen's default is today's date (issue #57).
        vm.load(month = 2, day = 29, category = "annual", localDate = jan16)
        vm.awaitIdle()

        assertEquals(1, bridge.lastMonth)
        assertEquals(16, bridge.lastDay)
        assertEquals("annual", bridge.lastCategory)
        assertEquals(jan16, bridge.lastLocalDate)
        assertNotNull(vm.state.value.result)
    }

    @Test
    fun entryLoadAlwaysUsesTheClockTodayNotTheLegacyFebTwentyNine() = runBlocking {
        val bridge = RecordingBridge()
        val vm = newViewModel(bridge, today = "2026-12-31")
        vm.load(month = 2, day = 29, category = "annual", localDate = jan16)
        vm.awaitIdle()

        assertEquals(12, bridge.lastMonth)
        assertEquals(31, bridge.lastDay)
    }

    @Test
    fun todayReturnsTheInjectedClockDate() {
        assertEquals(jan16, newViewModel(RecordingBridge(), today = "2026-01-16").today())
        assertEquals(LocalDate.parse("2026-12-31"), newViewModel(RecordingBridge(), today = "2026-12-31").today())
    }

    @Test
    fun rowsKeepTheServerComputedPerYearDates() = runBlocking {
        val bridge = RecordingBridge()
        // The server clamps Feb 29 to Feb 28 in 2025; the view model must
        // present each row's own date, never re-clamp the request or rows.
        bridge.result = YearOverYearResult(
            month = 2,
            day = 29,
            category = "annual",
            rows = listOf(
                YearOverYearRow(2024, LocalDate.parse("2024-02-29"), 19.0),
                YearOverYearRow(2025, LocalDate.parse("2025-02-28"), 28.0),
            ),
        )
        val vm = newViewModel(bridge)
        vm.select(month = 2, day = 29, category = "annual", localDate = jan16)
        vm.awaitIdle()

        val rows = vm.state.value.result?.rows ?: emptyList()
        assertEquals(
            listOf(
                YearOverYearRow(2024, LocalDate.parse("2024-02-29"), 19.0),
                YearOverYearRow(2025, LocalDate.parse("2025-02-28"), 28.0),
            ),
            rows,
        )
    }

    @Test
    fun aBridgeFailureSurfacesAsAnErrorWithoutAResult() = runBlocking {
        val bridge = RecordingBridge()
        bridge.failure = CoreError.Read("STORE_UNAVAILABLE", "store", "The store cannot be read.")
        val vm = newViewModel(bridge)
        vm.select(month = 2, day = 29, category = "annual", localDate = jan16)
        vm.awaitIdle()

        val state = vm.state.value
        assertNull(state.result)
        assertNotNull(state.error)
    }
}
