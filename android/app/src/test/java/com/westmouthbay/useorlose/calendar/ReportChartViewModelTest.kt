package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.CoreRead
import com.westmouthbay.useorlose.core.DatedBalanceRequest
import com.westmouthbay.useorlose.core.DatedBalanceResult
import com.westmouthbay.useorlose.core.DateRequest
import com.westmouthbay.useorlose.core.DayActivityResult
import com.westmouthbay.useorlose.core.ExpirationsResult
import com.westmouthbay.useorlose.core.HistoryResult
import com.westmouthbay.useorlose.core.MonthViewRequest
import com.westmouthbay.useorlose.core.MonthViewResult
import com.westmouthbay.useorlose.core.ParentalResult
import com.westmouthbay.useorlose.core.PayPeriodDetailResult
import com.westmouthbay.useorlose.core.RenderedArtifact
import com.westmouthbay.useorlose.core.RenderedHitRegions
import com.westmouthbay.useorlose.core.ReportResultEnvelope
import com.westmouthbay.useorlose.core.ReportsResult
import com.westmouthbay.useorlose.core.ValidationResult
import com.westmouthbay.useorlose.core.YearOverYearResult
import com.westmouthbay.useorlose.core.BalanceSeriesResult
import com.westmouthbay.useorlose.core.CumulativeUsageResult
import com.westmouthbay.useorlose.core.MonthReportResult
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorageSnapshot
import kotlinx.coroutines.CompletableDeferred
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
import java.time.LocalDate

/**
 * 8B state tests: selector->request mapping and the stale-response rejection
 * (`T-REP-CUM-01`), against a real store fixture and a recording fake bridge.
 */
class ReportChartViewModelTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private val jan16 = LocalDate.parse("2026-01-16")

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
        val published = runBlocking { coordinator.publish(candidate, expectedBase = null, fingerprint = "report-chart") }
        assertTrue("fixture rejected: $published", published is PublishResult.Published)
        return coordinator
    }

    private class RecordingBridge(
        val gateFor: (String) -> CompletableDeferred<Unit>? = { null },
    ) : CoreRead {
        val requests = mutableListOf<JSONObject>()

        override suspend fun reportResult(
            snapshot: StorageSnapshot,
            request: JSONObject,
            localDate: LocalDate,
        ): ReportResultEnvelope {
            requests += request
            gateFor(request.optString("category"))?.await()
            return ReportResultEnvelope(
                family = request.getString("family"),
                profile = request.optString("profile", "balance-1610"),
                rendererVersion = "1",
                assetsVersion = "1",
                result = JSONObject().put("request_category", request.optString("category")),
                request = request,
            )
        }

        override suspend fun renderArtifact(request: JSONObject): RenderedArtifact =
            RenderedArtifact(byteArrayOf(1, 2, 3), "sha", 3)

        override suspend fun renderHitRegions(request: JSONObject): RenderedHitRegions =
            RenderedHitRegions(emptyList())

        override suspend fun datedBalance(
            snapshot: StorageSnapshot,
            request: DatedBalanceRequest,
            localDate: LocalDate,
        ): DatedBalanceResult = error("unused")

        override suspend fun monthView(
            snapshot: StorageSnapshot,
            request: MonthViewRequest,
            localDate: LocalDate,
        ): MonthViewResult = error("unused")

        override suspend fun payPeriod(
            snapshot: StorageSnapshot,
            request: DateRequest,
            localDate: LocalDate,
        ): PayPeriodDetailResult = error("unused")

        override suspend fun dayActivity(
            snapshot: StorageSnapshot,
            request: DateRequest,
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
        ): BalanceSeriesResult = error("unused")

        override suspend fun validate(snapshot: StorageSnapshot): ValidationResult = error("unused")

        override suspend fun exportBackup(
            snapshot: StorageSnapshot,
            exportedAt: String,
            sourceLabel: String,
            localDate: LocalDate,
        ): String = error("unused")

        override suspend fun monthReport(
            snapshot: StorageSnapshot,
            year: Int,
            month: Int,
            localDate: LocalDate,
        ): MonthReportResult = error("unused")

        override suspend fun yearOverYear(
            snapshot: StorageSnapshot,
            month: Int,
            day: Int,
            category: String,
            localDate: LocalDate,
        ): YearOverYearResult = error("unused")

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
            yearEnd: LocalDate,
            localDate: LocalDate,
        ): DatedBalanceResult = error("unused")
    }

    @Test
    fun beginSendsTheBalanceRequestAndStoresResultAndPng() = runBlocking {
        val bridge = RecordingBridge()
        val vm = ReportChartViewModel(bridge, publishedStore(), null, this)
        val request = JSONObject()
            .put("family", "balance")
            .put("year", 2026)
            .put("category", "annual")
            .put("profile", "balance-1610")
        vm.begin("balance", 2026, request, jan16)
        vm.awaitIdle()
        val state = vm.state.value
        assertFalse(state.loading)
        assertNull(state.error)
        assertNotNull(state.envelope)
        assertEquals("balance", state.envelope?.family)
        assertEquals("annual", state.envelope?.result?.optString("request_category"))
        assertNotNull(state.pngBytes)
        assertEquals(listOf("annual"), bridge.requests.map { it.getString("category") })
    }

    @Test
    fun staleResponseNeverOverwritesTheNewerSelection() = runBlocking {
        val annualGate = CompletableDeferred<Unit>()
        val bridge = RecordingBridge { category -> if (category == "annual") annualGate else null }
        val vm = ReportChartViewModel(bridge, publishedStore(), null, this)

        vm.begin(
            "balance", 2026,
            JSONObject().put("family", "balance").put("year", 2026).put("category", "annual").put("profile", "balance-1610"),
            jan16,
        )
        // Let the first request reach the bridge (it is parked on the gate).
        withTimeout(5_000) {
            while (bridge.requests.isEmpty()) {
                kotlinx.coroutines.yield()
            }
        }
        vm.begin(
            "balance", 2026,
            JSONObject().put("family", "balance").put("year", 2026).put("category", "sick").put("profile", "balance-1610"),
            jan16,
        )
        withTimeout(5_000) {
            while (vm.state.value.envelope == null) {
                kotlinx.coroutines.yield()
            }
        }
        assertEquals("sick", vm.state.value.envelope?.result?.optString("request_category"))

        // Release the stale annual response; it must be discarded, not applied.
        annualGate.complete(Unit)
        vm.awaitIdle()
        assertEquals("sick", vm.state.value.envelope?.result?.optString("request_category"))
    }
}
