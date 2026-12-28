package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.CorrectEntryPreview
import com.westmouthbay.useorlose.core.CorrectEntryRequest
import com.westmouthbay.useorlose.core.CoreError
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
import org.junit.Assert.assertNull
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
                emptyList(),
            )

        override suspend fun parental(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            year: Int,
            asOf: LocalDate,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.ParentalResult =
            com.westmouthbay.useorlose.core.ParentalResult(year, null, null, emptyList(), null, null, null, null, null, null, null, null, emptyList(), emptyList(), emptyList())

        override suspend fun yearEndBalance(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            asOf: LocalDate,
            year: Int,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.ScheduledYearEndResult = error("unused")

        override suspend fun reportResult(
            snapshot: StorageSnapshot,
            request: org.json.JSONObject,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.ReportResultEnvelope = error("unused")

        override suspend fun renderArtifact(request: org.json.JSONObject): com.westmouthbay.useorlose.core.RenderedArtifact =
            error("unused")

        override suspend fun renderHitRegions(request: org.json.JSONObject): com.westmouthbay.useorlose.core.RenderedHitRegions =
            error("unused")

        override suspend fun categoryLabels(): List<com.westmouthbay.useorlose.core.CategoryLabel>? = null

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

        /** When true, correction previews fail with the core date error. */
        var rejectDate = false

        override suspend fun dayOptions(
            year: Int,
            date: LocalDate,
            ledgerJson: String,
            configJson: String?,
        ): com.westmouthbay.useorlose.core.DayEditorOptions =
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
            if (rejectDate) {
                throw CoreError.Read(
                    "DATE_OUTSIDE_LEAVE_YEAR",
                    "date",
                    "DATE_OUTSIDE_LEAVE_YEAR: The corrected date must be within this entry's leave year. " +
                        "To use a different leave year, add the entry there and review this entry separately.",
                )
            }
            requests += "correct:${request.transactionId}=${request.hours}:date=${request.date}:direction=${request.direction}:category=${request.category}"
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

        override suspend fun correctOptions(year: Int, transactionId: String, ledgerJson: String): List<String> =
            listOf("used", "earned", "worked", "adjusted")

        override suspend fun previewDeleteEntry(request: DeleteEntryRequest): EditResult {
            requests += "delete:${request.transactionId}"
            val ledger = JSONObject(request.ledgerJson)
            val rows = ledger.getJSONArray("transactions")
            val kept = JSONArray()
            var keptHours = 0.0
            for (index in 0 until rows.length()) {
                val row = rows.getJSONObject(index)
                if (row.getString("id") != request.transactionId) {
                    kept.put(row)
                    keptHours += row.optDouble("hours", 0.0)
                }
            }
            ledger.put("transactions", kept)
            return EditResult(
                mapOf("leave_years/${request.year}.json" to ledger.toString()),
                EditPreview.Delete(
                    DeleteEntryPreview(
                        year = request.year,
                        transactionId = request.transactionId,
                        category = "annual",
                        entryDate = LocalDate.parse("2026-01-16"),
                        entryDateBalanceHours = 88.0 + keptHours,
                        leaveYearEnd = LocalDate.parse("2027-01-09"),
                        yearEndBalanceHours = 237.0 + keptHours,
                    ),
                ),
            )
        }
    }

    /** A history read derived from the actual store ledgers (two-year aware). */
    private class StoreBridge : com.westmouthbay.useorlose.core.CoreRead by FakeBridge() {
        override suspend fun history(
            snapshot: StorageSnapshot,
            start: LocalDate,
            end: LocalDate,
            localDate: LocalDate,
        ): HistoryResult {
            val rows = mutableListOf<HistoryRow>()
            for ((name, text) in snapshot.files) {
                if (!name.startsWith("leave_years/") || !name.endsWith(".json")) continue
                val ledger = JSONObject(text)
                val year = ledger.getInt("leave_year")
                val transactions = ledger.optJSONArray("transactions") ?: continue
                for (index in 0 until transactions.length()) {
                    val tx = transactions.getJSONObject(index)
                    val date = LocalDate.parse(tx.getString("date"))
                    if (date.isBefore(start) || date.isAfter(end)) continue
                    val source = tx.optString("source", "")
                    val system = tx.optBoolean("carryover_generated", false) ||
                        source in setOf("auto_accrual", "forced-balance", "expiration-engine", "expiration-rollover")
                    val effective = !tx.optBoolean("void", false) &&
                        tx.optString("status", "planned") !in setOf("denied", "cancelled")
                    rows += HistoryRow(
                        year = year,
                        id = tx.getString("id"),
                        date = date,
                        category = tx.getString("category"),
                        direction = tx.optString("direction", ""),
                        hours = tx.getDouble("hours"),
                        status = tx.optString("status", "planned"),
                        source = source,
                        description = tx.optString("description", ""),
                        kind = if (system) "system" else "ordinary",
                        effective = effective,
                        editable = !system && effective,
                    )
                }
            }
            rows.sortWith(compareBy({ it.date }, { it.id }))
            return HistoryResult(start, end, rows)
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

    private fun validLedger(
        year: Int = 2026,
        startDateText: String = "2026-01-11",
        rows: List<JSONObject> = emptyList(),
    ): String {
        val startDate = LocalDate.parse(startDateText)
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
        val transactions = JSONArray()
        rows.forEach { transactions.put(it) }
        return JSONObject()
            .put("schema_version", 1)
            .put("leave_year", year)
            .put("leave_year_start", startDate.toString())
            .put("leave_year_end", current.minusDays(1).toString())
            .put("pay_period_count", 26)
            .put("pay_periods", periods)
            .put("annual_leave_accrual_hours", 0.0)
            .put("sick_leave_accrual_hours", 0.0)
            .put("starting_balances", JSONObject().put("annual", 100.0))
            .put("carryover_from_previous_year", JSONObject())
            .put("transactions", transactions)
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

    private fun seededStoreWithTransactions(
        root: File,
        rows: List<JSONObject>,
        secondYearRows: List<JSONObject> = emptyList(),
    ): StoreCoordinator {
        val coordinator = StoreCoordinator(root)
        val candidate = StoreCandidate()
        candidate.put("config.json", "{\"schema_version\":1,\"defaults\":{}}")
        candidate.put("leave_years/2026.json", validLedger(rows = rows))
        if (secondYearRows.isNotEmpty()) {
            candidate.put(
                "leave_years/2027.json",
                validLedger(year = 2027, startDateText = "2027-01-10", rows = secondYearRows),
            )
        }
        assertTrue(
            runBlocking { coordinator.publish(candidate, null, "base") } is PublishResult.Published,
        )
        return coordinator
    }

    private fun ordinaryRow(
        id: String,
        date: String,
        category: String = "annual",
        direction: String = "used",
        hours: Double = 2.0,
        description: String = "",
        source: String = "manual",
    ): JSONObject = JSONObject()
        .put("id", id)
        .put("date", date)
        .put("category", category)
        .put("direction", direction)
        .put("hours", hours)
        .put("description", description)
        .put("status", "approved")
        .put("source", source)

    @Test
    fun beginForEntrySelectsStoredYearAndId() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStoreWithTransactions(
            root,
            rows = listOf(ordinaryRow("20260116-001", "2026-01-16", hours = 2.0, description = "Payroll")),
            secondYearRows = listOf(ordinaryRow("20260116-001", "2026-01-16", hours = 5.0)),
        )
        val vm = viewModel(coordinator, StoreBridge(), FakeEditing())
        vm.beginForEntry(2026, "20260116-001", LocalDate.parse("2026-01-16"))
        vm.awaitIdle()

        val state = vm.state.value
        assertEquals(HistoryStep.CORRECT, state.step)
        assertEquals(2026, state.selected?.year)
        assertEquals("20260116-001", state.selected?.id)
        assertEquals(2.0, state.selected?.hours ?: -1.0, 0.0)
        assertEquals("2.00", state.correctedHours)
        assertEquals("2026-01-16", state.correctedDate)
        assertEquals("used", state.correctedDirection)
        assertTrue(state.directEntry)
    }

    @Test
    fun beginForEntryDoesNotSelectMissingOrProtectedRow() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStoreWithTransactions(
            root,
            rows = listOf(
                ordinaryRow("20260116-001", "2026-01-16", hours = 2.0),
                ordinaryRow("20260116-002", "2026-01-16", hours = 1.0, source = "auto_accrual"),
            ),
        )
        val vm = viewModel(coordinator, StoreBridge(), FakeEditing())
        vm.beginForEntry(2026, "20260116-099", LocalDate.parse("2026-01-16"))
        vm.awaitIdle()
        var state = vm.state.value
        assertEquals(HistoryStep.LIST, state.step)
        assertEquals("ENTRY_UNAVAILABLE", state.error?.code)

        vm.beginForEntry(2026, "20260116-002", LocalDate.parse("2026-01-16"))
        vm.awaitIdle()
        state = vm.state.value
        assertEquals(HistoryStep.LIST, state.step)
        assertEquals("ENTRY_UNAVAILABLE", state.error?.code)
    }

    @Test
    fun correctionSendsChangedDateAndDirectionWithoutChangingCategory() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStoreWithTransactions(
            root,
            rows = listOf(ordinaryRow("20260116-001", "2026-01-16", hours = 1.0)),
        )
        val editing = FakeEditing()
        val vm = viewModel(coordinator, StoreBridge(), editing)
        vm.beginForEntry(2026, "20260116-001", LocalDate.parse("2026-01-16"))
        vm.awaitIdle()
        vm.onCorrectedHoursChanged("2")
        vm.onCorrectedDateChanged("2026-01-18")
        vm.onCorrectedDirectionChanged("earned")
        vm.onReasonChanged("Payroll review")
        vm.onSaveCorrection()
        vm.awaitIdle()

        assertTrue(vm.state.value.published)
        val request = editing.requests.firstOrNull { it.startsWith("correct:20260116-001") }
        assertTrue(request != null)
        assertTrue(checkNotNull(request).contains("date=2026-01-18"))
        assertTrue(request.contains("direction=earned"))
        assertTrue(request.contains("category=null"))
    }

    @Test
    fun malformedDateShowsFieldErrorWithoutBridgeCall() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStoreWithTransactions(
            root,
            rows = listOf(ordinaryRow("20260116-001", "2026-01-16", hours = 1.0)),
        )
        val editing = FakeEditing()
        val vm = viewModel(coordinator, StoreBridge(), editing)
        vm.beginForEntry(2026, "20260116-001", LocalDate.parse("2026-01-16"))
        vm.awaitIdle()
        vm.onCorrectedHoursChanged("2")
        vm.onReasonChanged("Payroll review")
        vm.onCorrectedDateChanged("01/18/2026")
        vm.onSaveCorrection()
        vm.awaitIdle()

        assertTrue(editing.requests.isEmpty())
        assertEquals(HistoryStep.CORRECT, vm.state.value.step)
        assertTrue(vm.state.value.correctedDateError != null)
        assertTrue(!vm.state.value.published)
    }

    @Test
    fun staleCorrectionRefreshesUntouchedDefaultsAndRequiresSecondSave() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStoreWithTransactions(
            root,
            rows = listOf(ordinaryRow("20260116-001", "2026-01-16", hours = 1.0)),
        )
        val editing = FakeEditing()
        val vm = viewModel(coordinator, StoreBridge(), editing)
        vm.beginForEntry(2026, "20260116-001", LocalDate.parse("2026-01-16"))
        vm.awaitIdle()
        vm.onCorrectedHoursChanged("3")
        vm.onReasonChanged("Payroll review")
        val before = vm.state.value.correctedDate

        val base = (coordinator.open() as OpenResult.Ready).snapshot
        val ledger = JSONObject(base.files.getValue("leave_years/2026.json"))
        ledger.getJSONArray("transactions").getJSONObject(0).put("date", "2026-01-17")
        val candidate = StoreCandidate(base.files).put("leave_years/2026.json", ledger.toString())
        val concurrent = coordinator.publish(candidate, base.generationId, "history-edit") as PublishResult.Published

        vm.onSaveCorrection()
        vm.awaitIdle()
        assertTrue(editing.requests.isEmpty())
        assertTrue(vm.state.value.stale)
        assertEquals(HistoryStep.CORRECT, vm.state.value.step)
        assertEquals("3", vm.state.value.correctedHours)
        assertEquals("Payroll review", vm.state.value.reason)
        // The untouched date prefill follows the refreshed row.
        assertEquals("2026-01-17", vm.state.value.correctedDate)
        assertTrue(vm.state.value.correctedDate != before)
        assertEquals(concurrent.generationId, (coordinator.open() as OpenResult.Ready).snapshot.generationId)

        vm.onSaveCorrection()
        vm.awaitIdle()
        assertTrue(vm.state.value.published)
        assertEquals(1, editing.requests.count { it.startsWith("correct:20260116-001") })
    }

    @Test
    fun outOfYearDateShowsTheFieldErrorWithoutTheMachineCode() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStoreWithTransactions(
            root,
            rows = listOf(ordinaryRow("20260116-001", "2026-01-16", hours = 1.0)),
        )
        val editing = FakeEditing().apply { rejectDate = true }
        val vm = viewModel(coordinator, StoreBridge(), editing)
        vm.beginForEntry(2026, "20260116-001", LocalDate.parse("2026-01-16"))
        vm.awaitIdle()
        vm.onCorrectedHoursChanged("2")
        vm.onReasonChanged("Payroll review")
        vm.onCorrectedDateChanged("2026-01-10")
        vm.onSaveCorrection()
        vm.awaitIdle()

        assertEquals(HistoryStep.CORRECT, vm.state.value.step)
        assertTrue(!vm.state.value.published)
        assertNull(vm.state.value.error)
        assertTrue(
            vm.state.value.correctedDateError?.startsWith("The corrected date must be within") == true,
        )
        assertTrue(vm.state.value.correctedDateError?.contains("DATE_OUTSIDE_LEAVE_YEAR") != true)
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
        vm.awaitIdle()

        // The reviewed balance preview loads before confirmation is possible.
        val preview = vm.state.value.preview as? EditPreview.Delete
        assertTrue(preview != null)
        assertTrue(checkNotNull(preview).value.entryDateBalanceHours != null)
        assertTrue(preview.value.yearEndBalanceHours != null)
        assertTrue(vm.state.value.previewedFiles != null)
        assertTrue(vm.state.value.previewedBase != null)
        assertTrue(editing.requests.any { it == "delete:20260116-001" })

        vm.onDelete()
        vm.awaitIdle()
        assertTrue(vm.state.value.published)
        // The confirmation publishes the previewed files without a second preview.
        assertEquals(1, editing.requests.count { it == "delete:20260116-001" })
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
                .put("direction", "used").put("status", "approved").put("source", "manual").put("hours", 1.0),
        )
        ordinary.getJSONArray("transactions").put(
            JSONObject().put("id", "20260116-002").put("date", "2026-01-16").put("category", "annual")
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
        vm.awaitIdle()
        assertEquals(1.0, checkNotNull(vm.state.value.selected).hours, 0.0)
        val firstPreview = vm.state.value.preview as? EditPreview.Delete
        assertTrue(firstPreview != null)
        assertEquals(90.0, checkNotNull(firstPreview).value.entryDateBalanceHours ?: -1.0, 0.0)

        val base = (coordinator.open() as OpenResult.Ready).snapshot
        val revised = JSONObject(base.files.getValue(path))
        revised.getJSONArray("transactions").getJSONObject(0).put("hours", 6.0)
        revised.getJSONArray("transactions").getJSONObject(1).put("hours", 3.0)
        val candidate = StoreCandidate(base.files).put(path, revised.toString())
        val concurrent = coordinator.publish(candidate, base.generationId, "history-edit") as PublishResult.Published

        vm.onDelete()
        vm.awaitIdle()
        assertTrue(vm.state.value.stale)
        assertEquals(HistoryStep.DELETE, vm.state.value.step)
        assertEquals(6.0, checkNotNull(vm.state.value.selected).hours, 0.0)
        val stillReviewed = (coordinator.open() as OpenResult.Ready).snapshot
        assertEquals(concurrent.generationId, stillReviewed.generationId)
        assertEquals(revised.toString(), stillReviewed.files.getValue(path))
        // The refreshed preview reflects the changed row.
        val refreshedPreview = vm.state.value.preview as? EditPreview.Delete
        assertTrue(refreshedPreview != null)
        assertTrue(refreshedPreview!!.value.entryDateBalanceHours != firstPreview.value.entryDateBalanceHours)

        vm.onDelete()
        vm.awaitIdle()
        assertTrue(vm.state.value.published)
        val applied = (coordinator.open() as OpenResult.Ready).snapshot
        assertEquals(1, JSONObject(applied.files.getValue(path)).getJSONArray("transactions").length())
        assertEquals("20260116-002", JSONObject(applied.files.getValue(path)).getJSONArray("transactions").getJSONObject(0).getString("id"))
    }
}
