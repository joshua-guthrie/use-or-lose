package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.CoreRead
import com.westmouthbay.useorlose.core.DatedBalanceRequest
import com.westmouthbay.useorlose.core.HitRegion
import com.westmouthbay.useorlose.core.HistoryRow
import com.westmouthbay.useorlose.core.DatedBalanceResult
import com.westmouthbay.useorlose.core.ScheduledYearEndResult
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
        val regionPayloads = mutableListOf<JSONObject>()
        val renderRequests = mutableListOf<JSONObject>()
        var cannedRegions: List<HitRegion> = emptyList()
        var resultJson: (JSONObject) -> JSONObject = {
            JSONObject().put("request_category", it.optString("category"))
        }
        var historyGateFor: (LocalDate) -> CompletableDeferred<Unit>? = { null }
        val historyCalls = mutableListOf<Pair<LocalDate, LocalDate>>()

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
                result = resultJson(request),
                request = request,
            )
        }

        override suspend fun renderArtifact(request: JSONObject): RenderedArtifact {
            renderRequests += request
            return RenderedArtifact(byteArrayOf(1, 2, 3), "sha", 3)
        }

        override suspend fun renderHitRegions(request: JSONObject): RenderedHitRegions {
            regionPayloads += request
            return RenderedHitRegions(cannedRegions)
        }

        override suspend fun categoryLabels(): List<com.westmouthbay.useorlose.core.CategoryLabel>? = null

        override suspend fun history(
            snapshot: StorageSnapshot,
            start: LocalDate,
            end: LocalDate,
            localDate: LocalDate,
        ): HistoryResult {
            historyCalls += start to end
            historyGateFor(start)?.await()
            return HistoryResult(
                start = start,
                end = end,
                rows = listOf(
                    HistoryRow(
                        year = start.year,
                        date = start,
                        category = "annual",
                        direction = "used",
                        hours = 8.0,
                        status = "approved",
                        source = "manual",
                        description = "",
                        kind = "ordinary",
                        id = "tap-$start",
                        effective = true,
                        editable = true,
                    ),
                ),
            )
        }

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
            localDate: LocalDate,
        ): ScheduledYearEndResult = error("unused")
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
    fun heatmapBeginFetchesOnlyTheMonthlyGrid() = runBlocking {
        // Issue #108: the heatmap screen always sends view=monthly, and the
        // view model fetches exactly that one result + one PNG. The old #85
        // behavior (a second view=monthly fetch beside the view=year strip)
        // is gone, so a single reportResult call must carry the monthly view.
        val bridge = RecordingBridge()
        bridge.resultJson = { it }
        val vm = ReportChartViewModel(bridge, publishedStore(), null, this)
        vm.begin(
            "heatmap", 2026,
            JSONObject()
                .put("family", "heatmap")
                .put("year", 2026)
                .put("view", "monthly")
                .put("filter_key", "all-used")
                .put("profile", "analytics-1610"),
            jan16,
        )
        vm.awaitIdle()
        val state = vm.state.value
        assertFalse(state.loading)
        assertNull(state.error)
        assertNotNull(state.envelope)
        assertEquals("heatmap", state.envelope?.family)
        assertNotNull(state.pngBytes)
        // One typed-result request only; it is the monthly grid request.
        assertEquals(1, bridge.requests.size)
        assertEquals("monthly", bridge.requests.single().getString("view"))
        assertEquals("all-used", bridge.requests.single().getString("filter_key"))
    }

    @Test
    fun beginZoomRendersTheHiResProfile() = runBlocking {
        // Issue #114: the zoom render uses the family's true 4x re-render
        // profile with the same envelope (same result, same renderer/assets
        // versions).
        val bridge = RecordingBridge()
        val vm = ReportChartViewModel(bridge, publishedStore(), null, this)
        vm.begin(
            "balance", 2026,
            JSONObject().put("family", "balance").put("year", 2026).put("category", "annual").put("profile", "balance-1610"),
            jan16,
        )
        vm.awaitIdle()
        vm.beginZoom()
        vm.awaitIdle()
        val state = vm.state.value
        assertFalse(state.zoomLoading)
        assertFalse(state.zoomError)
        assertNotNull(state.zoomBytes)
        // begin() rendered once (the standard chart); beginZoom rendered the
        // hi-res payload.
        assertEquals(2, bridge.renderRequests.size)
        val hiPayload = bridge.renderRequests[1].getJSONObject("payload")
        assertEquals("balance-6440", hiPayload.getString("profile"))
        assertEquals("balance", hiPayload.getString("family"))
        assertEquals(state.envelope?.rendererVersion, hiPayload.getString("renderer_version"))
        assertEquals(state.envelope?.assetsVersion, hiPayload.getString("assets_version"))
        assertEquals(state.envelope?.result.toString(), hiPayload.getJSONObject("result").toString())
        // The standard chart on screen is unchanged by the zoom render.
        assertNotNull(state.pngBytes)
    }

    @Test
    fun heatmapZoomUsesTheMonthlyHiResProfile() = runBlocking {
        val bridge = RecordingBridge()
        bridge.resultJson = { it }
        val vm = ReportChartViewModel(bridge, publishedStore(), null, this)
        vm.begin(
            "heatmap", 2026,
            JSONObject()
                .put("family", "heatmap")
                .put("year", 2026)
                .put("view", "monthly")
                .put("filter_key", "all-used")
                .put("profile", "analytics-1610"),
            jan16,
        )
        vm.awaitIdle()
        vm.beginZoom()
        vm.awaitIdle()
        assertNotNull(vm.state.value.zoomBytes)
        val hiPayload = bridge.renderRequests.last().getJSONObject("payload")
        assertEquals("heatmap-monthly-3456", hiPayload.getString("profile"))
    }

    @Test
    fun everyZoomableFamilyPicksItsHiResProfile() = runBlocking {
        // Issue #114: every zoom path must request the family's true 4x
        // re-render - balance/comparison share balance-6440, the analytics
        // drawers share analytics-6440, and the pay-period sheet uses
        // pay-period-8800.
        val cases = listOf(
            Triple("balance", JSONObject().put("category", "annual"), "balance-6440"),
            Triple("comparison", JSONObject().put("category", "annual"), "balance-6440"),
            Triple("seasonality", JSONObject().put("grouping", "month"), "analytics-6440"),
            Triple("cumulative", JSONObject().put("categories", JSONArray().put("annual")), "analytics-6440"),
            Triple("pay_period", JSONObject(), "pay-period-8800"),
        )
        for ((family, extra, expectedProfile) in cases) {
            val bridge = RecordingBridge()
            bridge.resultJson = { it }
            val vm = ReportChartViewModel(bridge, publishedStore(), null, this)
            val request = JSONObject()
                .put("family", family)
                .put("year", 2026)
                .put("profile", "analytics-1610")
            for (key in extra.keys()) {
                request.put(key, extra.get(key))
            }
            vm.begin(family, 2026, request, jan16)
            vm.awaitIdle()
            vm.beginZoom()
            vm.awaitIdle()
            assertNotNull("$family zoom render failed", vm.state.value.zoomBytes)
            val hiPayload = bridge.renderRequests.last().getJSONObject("payload")
            assertEquals("$family hi-res profile", expectedProfile, hiPayload.getString("profile"))
        }
    }

    @Test
    fun aNewSelectionClearsTheZoomArtifact() = runBlocking {
        val bridge = RecordingBridge()
        val vm = ReportChartViewModel(bridge, publishedStore(), null, this)
        vm.begin(
            "balance", 2026,
            JSONObject().put("family", "balance").put("year", 2026).put("category", "annual").put("profile", "balance-1610"),
            jan16,
        )
        vm.awaitIdle()
        vm.beginZoom()
        vm.awaitIdle()
        assertNotNull(vm.state.value.zoomBytes)
        // A fresh selection invalidates the old hi-res artifact.
        vm.begin(
            "balance", 2026,
            JSONObject().put("family", "balance").put("year", 2026).put("category", "sick").put("profile", "balance-1610"),
            jan16,
        )
        vm.awaitIdle()
        assertNull(vm.state.value.zoomBytes)
        assertFalse(vm.state.value.zoomLoading)
        assertFalse(vm.state.value.zoomError)
    }

    @Test
    fun loadYearsListsTheStoredLeaveYears() = runBlocking {
        // Issue #108 follow-up: the heatmap year chip's options come from
        // the store's leave_years/*.json files.
        val bridge = RecordingBridge()
        val vm = ReportChartViewModel(bridge, publishedStore(), null, this)
        vm.loadYears()
        vm.awaitIdle()
        assertEquals(listOf(2026), vm.state.value.years)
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

    @Test
    fun beginAlsoRequestsHitRegionsAndStoresThem() = runBlocking {
        val bridge = RecordingBridge()
        bridge.cannedRegions = listOf(
            HitRegion(key = "period_end=2026-01-24", x0 = 121, y0 = 695, x1 = 139, y1 = 713),
        )
        val vm = ReportChartViewModel(bridge, publishedStore(), null, this)
        vm.begin(
            "balance", 2026,
            JSONObject().put("family", "balance").put("year", 2026).put("category", "annual").put("profile", "balance-1610"),
            jan16,
        )
        vm.awaitIdle()
        assertEquals(1, bridge.regionPayloads.size)
        assertEquals("balance", bridge.regionPayloads[0].getJSONObject("payload").getString("family"))
        assertEquals(1, vm.state.value.regions.size)
        assertEquals("period_end=2026-01-24", vm.state.value.regions[0].key)
    }

    @Test
    fun selectionSurvivesDismissEntries() = runBlocking {
        val bridge = RecordingBridge()
        bridge.resultJson = {
            JSONObject()
                .put("points", JSONArray().put(JSONObject().put("date", "2026-01-13").put("hours", 17.0)))
                .put(
                    "transactions",
                    JSONArray().put(
                        JSONObject()
                            .put("id", "tx-1")
                            .put("date", "2026-01-13")
                            .put("category", "annual")
                            .put("direction", "used")
                            .put("hours", 8.0)
                            .put("description", ""),
                    ),
                )
        }
        val vm = ReportChartViewModel(bridge, publishedStore(), null, this)
        vm.begin(
            "cumulative", 2026,
            JSONObject().put("family", "cumulative").put("year", 2026).put("profile", "analytics-1610"),
            jan16,
        )
        vm.awaitIdle()
        vm.onRegionTapped("date=2026-01-13")
        vm.awaitIdle()
        val tapped = vm.state.value
        assertEquals("date=2026-01-13", tapped.selectedKey)
        assertTrue(tapped.entriesVisible)
        assertEquals(listOf("tx-1"), tapped.entries.map { it.entry.id })
        vm.dismissEntries()
        val dismissed = vm.state.value
        assertFalse(dismissed.entriesVisible)
        assertEquals("date=2026-01-13", dismissed.selectedKey)
    }

    @Test
    fun aStaleTapResponseNeverOverwritesTheNewerSelection() = runBlocking {
        val slowGate = CompletableDeferred<Unit>()
        val bridge = RecordingBridge()
        bridge.resultJson = {
            JSONObject()
                .put("rows", JSONArray().put(JSONObject().put("date", "2026-01-13")).put(JSONObject().put("date", "2026-01-14")))
        }
        bridge.historyGateFor = { start -> if (start == LocalDate.parse("2026-01-13")) slowGate else null }
        val vm = ReportChartViewModel(bridge, publishedStore(), null, this)
        vm.begin(
            "heatmap", 2026,
            JSONObject().put("family", "heatmap").put("year", 2026).put("view", "monthly").put("profile", "analytics-1610"),
            jan16,
        )
        vm.awaitIdle()
        // First tap parks on its history gate; second tap resolves.
        vm.onRegionTapped("date=2026-01-13")
        vm.onRegionTapped("date=2026-01-14")
        withTimeout(5_000) {
            while (!vm.state.value.entriesVisible || vm.state.value.entries.isEmpty()) {
                kotlinx.coroutines.yield()
            }
        }
        assertEquals("date=2026-01-14", vm.state.value.selectedKey)
        assertEquals("tap-2026-01-14", vm.state.value.entries.single().entry.id)

        // Release the stale tap; it must not overwrite the newer selection.
        slowGate.complete(Unit)
        vm.awaitIdle()
        assertEquals("date=2026-01-14", vm.state.value.selectedKey)
        assertEquals("tap-2026-01-14", vm.state.value.entries.single().entry.id)
    }
}
