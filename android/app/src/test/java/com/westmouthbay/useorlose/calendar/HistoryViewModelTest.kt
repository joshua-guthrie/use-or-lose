package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.CorrectEntryPreview
import com.westmouthbay.useorlose.core.CorrectEntryRequest
import com.westmouthbay.useorlose.core.DeleteEntryPreview
import com.westmouthbay.useorlose.core.DeleteEntryRequest
import com.westmouthbay.useorlose.core.EditPreview
import com.westmouthbay.useorlose.core.EditResult
import com.westmouthbay.useorlose.core.EditingRead
import com.westmouthbay.useorlose.core.HistoryResult
import com.westmouthbay.useorlose.core.HistoryRow
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorageSnapshot
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.time.LocalDate

/**
 * The Transactions history state machine against the real I04 writer:
 * the inclusive range read, row selection, correction and deletion with
 * the hidden internal id, and the single confirmed publish.
 */
class HistoryViewModelTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private class FakeBridge : com.westmouthbay.useorlose.core.CoreRead {
        override suspend fun datedBalance(
            snapshot: StorageSnapshot,
            request: com.westmouthbay.useorlose.core.DatedBalanceRequest,
            localDate: LocalDate,
        ) = error("unused")

        override suspend fun monthView(
            snapshot: StorageSnapshot,
            request: com.westmouthbay.useorlose.core.MonthViewRequest,
            localDate: LocalDate,
        ) = error("unused")

        override suspend fun payPeriod(
            snapshot: StorageSnapshot,
            request: com.westmouthbay.useorlose.core.DateRequest,
            localDate: LocalDate,
        ) = error("unused")

        override suspend fun dayActivity(
            snapshot: StorageSnapshot,
            request: com.westmouthbay.useorlose.core.DateRequest,
            localDate: LocalDate,
        ) = error("unused")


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
            )

        override suspend fun parental(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            year: Int,
            asOf: LocalDate,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.ParentalResult =
            com.westmouthbay.useorlose.core.ParentalResult(year, null, null, emptyList(), null, null, null, emptyList())

        override suspend fun yearEndBalance(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            asOf: LocalDate,
            year: Int,
            yearEnd: LocalDate,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.DatedBalanceResult = error("unused")

        override suspend fun history(
            snapshot: StorageSnapshot,
            start: LocalDate,
            end: LocalDate,
            localDate: LocalDate,
        ): HistoryResult = HistoryResult(
            start = start,
            end = end,
            rows = listOf(
                HistoryRow(
                    year = 2026,
                    id = "20260116-001",
                    date = LocalDate.parse("2026-01-16"),
                    category = "annual",
                    direction = "used",
                    hours = JSONObject(snapshot.files.getValue("leave_years/2026.json"))
                        .getJSONArray("transactions").optJSONObject(0)?.optDouble("hours", 2.0) ?: 2.0,
                    status = "approved",
                    source = "manual",
                    description = "Appointment",
                    kind = "ordinary",
                ),
                HistoryRow(
                    year = 2026,
                    id = "20260116-002",
                    date = LocalDate.parse("2026-01-16"),
                    category = "annual",
                    direction = "used",
                    hours = 1.0,
                    status = "approved",
                    source = "manual",
                    description = "",
                    kind = "ordinary",
                ),
                HistoryRow(
                    year = 2026,
                    id = "20260124-001",
                    date = LocalDate.parse("2026-01-24"),
                    category = "annual",
                    direction = "earned",
                    hours = 6.0,
                    status = "reconciled",
                    source = "auto_accrual",
                    description = "",
                    kind = "system",
                ),
            ),
        )
    }

    private class FakeEditing : EditingRead {
        val requests = mutableListOf<String>()

        override suspend fun dayOptions(year: Int, date: LocalDate, ledgerJson: String): com.westmouthbay.useorlose.core.DayEditorOptions =
            error("History tests do not use day-editing options.")

        private fun filesFor(request: Any): Map<String, String> = emptyMap()

        override suspend fun previewEditDay(request: com.westmouthbay.useorlose.core.EditDayRequest): EditResult =
            EditResult(filesFor(request), EditPreview.Day(com.westmouthbay.useorlose.core.EditDayPreview(
                request.year, request.date, request.category, request.direction, 0.0, 0.0,
                emptyList(), emptyList(), "", emptyList())))

        override suspend fun previewAddEntry(request: com.westmouthbay.useorlose.core.AddEntryRequest): EditResult =
            EditResult(filesFor(request), EditPreview.Add(com.westmouthbay.useorlose.core.AddEntryPreview(
                request.year, request.date, request.category, request.direction, request.hours,
                request.comment, request.status, emptyList())))

        override suspend fun previewCorrectEntry(request: CorrectEntryRequest): EditResult {
            requests += "correct:${request.transactionId}=${request.hours}"
            return EditResult(
                mapOf("leave_years/${request.year}.json" to request.ledgerJson),
                EditPreview.Correct(
                    CorrectEntryPreview(
                        year = request.year,
                        transactionId = request.transactionId,
                        hours = request.hours,
                        reason = request.reason,
                    ),
                ),
            )
        }

        override suspend fun previewDeleteEntry(request: DeleteEntryRequest): EditResult {
            requests += "delete:${request.transactionId}"
            val ledger = JSONObject(request.ledgerJson)
            val rows = ledger.getJSONArray("transactions")
            val kept = JSONArray()
            for (index in 0 until rows.length()) {
                val row = rows.getJSONObject(index)
                if (row.getString("id") != request.transactionId) kept.put(row)
            }
            ledger.put("transactions", kept)
            return EditResult(
                mapOf("leave_years/${request.year}.json" to ledger.toString()),
                EditPreview.Delete(
                    DeleteEntryPreview(
                        year = request.year,
                        transactionId = request.transactionId,
                    ),
                ),
            )
        }
    }

    private fun viewModel(
        coordinator: StoreCoordinator,
        bridge: com.westmouthbay.useorlose.core.CoreRead,
        editing: EditingRead,
    ): HistoryViewModel = HistoryViewModel(
        bridge = bridge,
        editing = editing,
        store = coordinator,
        providedScope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
    )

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
            .put("annual_leave_accrual_hours", 0.0)
            .put("sick_leave_accrual_hours", 0.0)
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
        assertTrue(
            runBlocking { coordinator.publish(candidate, null, "base") } is PublishResult.Published,
        )
        return coordinator
    }

    @Test
    fun listShowsRowsAndSystemKindSelectsDetailsWithoutEditActions() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val vm = viewModel(coordinator, FakeBridge(), FakeEditing())
        vm.begin(LocalDate.parse("2026-01-13"), LocalDate.parse("2026-01-24"))
        vm.awaitIdle()

        assertEquals(3, vm.state.value.rows.size)
        assertEquals("ordinary", vm.state.value.rows[0].kind)

        vm.onSelectRow(vm.state.value.rows.last())
        assertEquals(HistoryStep.DETAIL, vm.state.value.step)
        assertEquals("system", vm.state.value.selected?.kind)
    }

    @Test
    fun correctionPreviewAndConfirmPublishesOnce() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val editing = FakeEditing()
        val vm = viewModel(coordinator, FakeBridge(), editing)
        vm.begin(LocalDate.parse("2026-01-13"), LocalDate.parse("2026-01-24"))
        vm.awaitIdle()
        vm.onSelectRow(vm.state.value.rows.first())
        vm.onOpenCorrect()
        vm.onCorrectedHoursChanged("3")
        vm.onReasonChanged("Payroll review")
        vm.onSaveCorrection()
        vm.awaitIdle()
        assertTrue(vm.state.value.published)
        assertTrue(editing.requests.any { it.startsWith("correct:20260116-001") })
    }

    @Test
    fun correctionRequiresPositiveHoursAndAReason() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val vm = viewModel(coordinator, FakeBridge(), FakeEditing())
        vm.begin(LocalDate.parse("2026-01-13"), LocalDate.parse("2026-01-24"))
        vm.awaitIdle()
        vm.onSelectRow(vm.state.value.rows.first())
        vm.onOpenCorrect()
        vm.onCorrectedHoursChanged("-1")
        vm.onReasonChanged("")
        vm.onSaveCorrection()
        vm.awaitIdle()

        assertEquals(HistoryStep.CORRECT, vm.state.value.step)
        assertTrue(!vm.state.value.published)
        assertTrue(vm.state.value.error != null)
        assertTrue(vm.state.value.error?.message?.contains("hours") == true)
    }

    @Test
    fun deletionPreviewAndConfirmPublishesOnce() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val editing = FakeEditing()
        val vm = viewModel(coordinator, FakeBridge(), editing)
        vm.begin(LocalDate.parse("2026-01-13"), LocalDate.parse("2026-01-24"))
        vm.awaitIdle()
        vm.onSelectRow(vm.state.value.rows.first())
        vm.onOpenDelete()
        vm.onDelete()
        vm.awaitIdle()
        assertTrue(vm.state.value.published)
        assertTrue(editing.requests.any { it == "delete:20260116-001" })
    }

    @Test
    fun deletionRequiresAnotherConfirmationWhenTheSameIdChanges() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val path = "leave_years/2026.json"
        val empty = (coordinator.open() as OpenResult.Ready).snapshot
        val ordinary = JSONObject(empty.files.getValue(path))
        ordinary.getJSONArray("transactions").put(
            JSONObject().put("id", "20260116-001").put("date", "2026-01-16").put("category", "annual")
                .put("direction", "used").put("status", "approved").put("source", "manual").put("hours", 2.0),
        )
        val initial = StoreCandidate(empty.files).put(path, ordinary.toString())
        assertTrue(coordinator.publish(initial, empty.generationId, "history-fixture") is PublishResult.Published)
        val editing = FakeEditing()
        val vm = viewModel(coordinator, FakeBridge(), editing)
        vm.begin(LocalDate.parse("2026-01-13"), LocalDate.parse("2026-01-24"))
        vm.awaitIdle()
        vm.onSelectRow(vm.state.value.rows.first())
        vm.onOpenDelete()
        assertEquals(2.0, checkNotNull(vm.state.value.selected).hours, 0.0)

        val base = (coordinator.open() as OpenResult.Ready).snapshot
        val revised = JSONObject(base.files.getValue(path))
        revised.getJSONArray("transactions").getJSONObject(0).put("hours", 6.0)
        val candidate = StoreCandidate(base.files).put(path, revised.toString())
        val concurrent = coordinator.publish(candidate, base.generationId, "history-edit") as PublishResult.Published

        vm.onDelete()
        vm.awaitIdle()
        assertTrue(editing.requests.isEmpty())
        assertTrue(vm.state.value.stale)
        assertEquals(HistoryStep.DELETE, vm.state.value.step)
        assertEquals(6.0, checkNotNull(vm.state.value.selected).hours, 0.0)
        val stillReviewed = (coordinator.open() as OpenResult.Ready).snapshot
        assertEquals(concurrent.generationId, stillReviewed.generationId)
        assertEquals(revised.toString(), stillReviewed.files.getValue(path))

        vm.onDelete()
        vm.awaitIdle()
        assertTrue(vm.state.value.published)
        assertEquals(listOf("delete:20260116-001"), editing.requests)
        val applied = (coordinator.open() as OpenResult.Ready).snapshot
        assertEquals(0, JSONObject(applied.files.getValue(path)).getJSONArray("transactions").length())
    }
}
