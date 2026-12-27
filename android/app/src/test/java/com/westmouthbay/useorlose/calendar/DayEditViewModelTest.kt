package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.AddEntryPreview
import com.westmouthbay.useorlose.core.AddEntryRequest
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.DayEditorOptions
import com.westmouthbay.useorlose.core.DayEditorRow
import com.westmouthbay.useorlose.core.EditDayPreview
import com.westmouthbay.useorlose.core.EditDayRequest
import com.westmouthbay.useorlose.core.EditPreview
import com.westmouthbay.useorlose.core.EditResult
import com.westmouthbay.useorlose.core.EditingRead
import com.westmouthbay.useorlose.core.ParentalQuestion
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.time.LocalDate

private fun editableLedger(year: Int, start: String): String {
    val startDate = LocalDate.parse(start)
    val periods = JSONArray()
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
    val transactions = JSONArray()
    listOf(
        JSONObject()
            .put("id", "20260116-001")
            .put("date", "2026-01-16")
            .put("category", "annual")
            .put("direction", "used")
            .put("hours", 2.0)
            .put("description", "")
            .put("status", "approved")
            .put("source", "manual"),
        JSONObject()
            .put("id", "20260116-002")
            .put("date", "2026-01-16")
            .put("category", "annual")
            .put("direction", "used")
            .put("hours", 1.0)
            .put("description", "")
            .put("status", "approved")
            .put("source", "manual"),
        JSONObject()
            .put("id", "20260116-003")
            .put("date", "2026-01-16")
            .put("category", "sick")
            .put("direction", "used")
            .put("hours", 1.0)
            .put("description", "")
            .put("status", "approved")
            .put("source", "manual"),
    ).forEach { transactions.put(it) }
    val ledger = JSONObject()
        .put("schema_version", 1)
        .put("leave_year", year)
        .put("leave_year_start", start)
        .put("leave_year_end", currentStart.minusDays(1).toString())
        .put("pay_period_count", 26)
        .put("pay_periods", periods)
        .put("annual_leave_accrual_hours", 0.0)
        .put("sick_leave_accrual_hours", 0.0)
        .put("starting_balances", JSONObject().put("annual", 100.0).put("sick", 20.0))
        .put("carryover_from_previous_year", JSONObject())
        .put("transactions", transactions)
        .put("initialization", JSONObject())
        .put("rollover_status", JSONObject())
    return ledger.toString()
}

/**
 * The day editor state machine against the real I04 writer: group preview,
 * review with exact IDs, confirm, back-preserves-draft, mixed metadata and
 * stale bases. The fake editing bridge replaces the two annual-use rows
 * with one row carrying the reviewed values.
 */
class DayEditViewModelTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private class FakeEditing : EditingRead {
        val requests = mutableListOf<String>()

        /** When true, previewEditDay returns the mixed-metadata preview. */
        var mixed = false

        /** When set, Add/Edit previews return this question with no files. */
        var question: com.westmouthbay.useorlose.core.ParentalQuestion? = null

        /** When set, Add/Edit previews fail with this error before any result. */
        var hardBlock: CoreError? = null

        /** The number of accepted replays (requests carrying a review id). */
        var questionReplies = 0

        /** The increment the fake resolves for each request; null for none. */
        var increment: Double? = 0.25

        /** The configJson texts passed to dayOptions, in order. */
        val dayOptionConfigs = mutableListOf<String?>()

        private fun ledgerOf(files: Map<String, String>, year: Int): JSONObject =
            JSONObject(files.getValue("leave_years/$year.json"))

        override suspend fun dayOptions(
            year: Int,
            date: LocalDate,
            ledgerJson: String,
            configJson: String?,
        ): DayEditorOptions {
            dayOptionConfigs += configJson
            val stored = JSONObject(ledgerJson).getJSONArray("transactions")
            val rows = (0 until stored.length()).map { stored.getJSONObject(it) }
                .filter { it.getString("date") == date.toString() }
                .map { row ->
                    val status = row.optString("status", "planned")
                    val direction = row.getString("direction")
                    val effective = status !in setOf("denied", "cancelled") && !row.optBoolean("void") && direction != "voided"
                    DayEditorRow(
                        row.getString("category"),
                        direction,
                        row.getDouble("hours"),
                        status,
                        effective,
                        effective,
                        row.optString("description", ""),
                    )
                }
            val choices = mapOf(
                "annual" to listOf("used", "earned"),
                "sick" to listOf("used", "earned"),
                "fmla" to listOf("used"),
                "holiday" to listOf("used"),
                "admin" to listOf("used"),
                "overtime" to listOf("worked"),
            )
            return DayEditorOptions(choices, rows, checkNotNull(increment))
        }

        override suspend fun previewEditDay(request: EditDayRequest): EditResult {
            requests += "edit:${request.category}/${request.direction}=${request.hours}"
            hardBlock?.let { throw it }
            val ledger = ledgerOf(request.files, request.year)
            if (mixed) {
                val rows = ledger.getJSONArray("transactions")
                val mixedRows = (0 until rows.length()).map { rows.getJSONObject(it) }
                    .filter {
                        it.optString("date") == request.date.toString() &&
                            it.optString("category") == request.category &&
                            it.optString("direction") == request.direction
                    }
                    .map { row ->
                        com.westmouthbay.useorlose.core.MixedMetadataRow(
                            id = row.getString("id"),
                            category = row.getString("category"),
                            direction = row.optString("direction", ""),
                            hours = row.getDouble("hours"),
                            status = row.optString("status", "planned"),
                            source = row.optString("source", ""),
                            description = row.optString("description", ""),
                        )
                    }
                return EditResult(
                    files = emptyMap(),
                    preview = EditPreview.Mixed(
                        com.westmouthbay.useorlose.core.MixedMetadataPreview(
                            year = request.year,
                            date = request.date,
                            category = request.category,
                            direction = request.direction,
                            rows = mixedRows,
                        ),
                    ),
                )
            }
            val rows = ledger.getJSONArray("transactions")
            val kept = JSONArray()
            val removed = mutableListOf<String>()
            for (index in 0 until rows.length()) {
                val row = rows.getJSONObject(index)
                if (row.optString("date") == "2026-01-16" &&
                    row.optString("category") == request.category &&
                    row.optString("direction") == request.direction
                ) {
                    removed += row.getString("id")
                } else {
                    kept.put(row)
                }
            }
            if (request.hours > 0) {
                kept.put(
                    JSONObject()
                        .put("id", "20260116-009")
                        .put("date", "2026-01-16")
                        .put("category", request.category)
                        .put("direction", request.direction)
                        .put("hours", request.hours)
                        .put("description", request.comment ?: "")
                        .put("status", "reconciled")
                        .put("source", "set-day"),
                )
            }
            ledger.put("transactions", kept)
            val accepted = mapOf("leave_years/${request.year}.json" to ledger.toString())
            val preview = EditPreview.Day(
                EditDayPreview(
                    year = request.year,
                    date = request.date,
                    category = request.category,
                    direction = request.direction,
                    beforeHours = 3.0,
                    afterHours = request.hours,
                    removedTransactionIds = removed,
                    createdTransactionIds = if (request.hours > 0) listOf("20260116-009") else emptyList(),
                    comment = request.comment ?: "",
                    protectedRows = emptyList(),
                ),
            )
            if (request.reviewId != null) {
                questionReplies += 1
                return EditResult(
                    files = accepted,
                    preview = preview,
                    reviewId = request.reviewId,
                    writeTimestamp = request.writeTimestamp,
                    questions = emptyList(),
                )
            }
            val pending = question
            return if (pending != null) {
                EditResult(
                    files = emptyMap(),
                    preview = preview,
                    reviewId = "review-1",
                    writeTimestamp = "2026-01-16T10:00:00",
                    questions = listOf(pending),
                )
            } else {
                EditResult(
                    files = accepted,
                    preview = preview,
                    reviewId = "review-1",
                    writeTimestamp = "2026-01-16T10:00:00",
                    questions = emptyList(),
                )
            }
        }

        override suspend fun previewCorrectEntry(
            request: com.westmouthbay.useorlose.core.CorrectEntryRequest,
        ): EditResult {
            requests += "correct:${request.transactionId}=${request.hours}"
            return EditResult(
                files = mapOf("leave_years/${request.year}.json" to request.ledgerJson),
                preview = EditPreview.Correct(
                    com.westmouthbay.useorlose.core.CorrectEntryPreview(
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

        override suspend fun previewDeleteEntry(
            request: com.westmouthbay.useorlose.core.DeleteEntryRequest,
        ): EditResult {
            requests += "delete:${request.transactionId}"
            return EditResult(
                files = mapOf("leave_years/${request.year}.json" to request.ledgerJson),
                preview = EditPreview.Delete(
                    com.westmouthbay.useorlose.core.DeleteEntryPreview(
                        year = request.year,
                        transactionId = request.transactionId,
                        category = "annual",
                        entryDate = LocalDate.parse("2026-01-16"),
                        entryDateBalanceHours = 90.0,
                        leaveYearEnd = LocalDate.parse("2027-01-09"),
                        yearEndBalanceHours = 239.0,
                    ),
                ),
            )
        }

        override suspend fun previewAddEntry(request: AddEntryRequest): EditResult {
            requests += "add:${request.category}/${request.direction}=${request.hours}"
            hardBlock?.let { throw it }
            val ledger = ledgerOf(request.files, request.year)
            val rows = ledger.getJSONArray("transactions")
            rows.put(
                JSONObject()
                    .put("id", "20260116-010")
                    .put("date", request.date.toString())
                    .put("category", request.category)
                    .put("direction", request.direction)
                    .put("hours", request.hours)
                    .put("description", request.comment)
                    .put("status", request.status)
                    .put("source", "manual"),
            )
            ledger.put("transactions", rows)
            val accepted = mapOf("leave_years/${request.year}.json" to ledger.toString())
            val preview = EditPreview.Add(
                AddEntryPreview(
                    year = request.year,
                    date = request.date,
                    category = request.category,
                    direction = request.direction,
                    hours = request.hours,
                    comment = request.comment,
                    status = request.status,
                    createdTransactionIds = listOf("20260116-010"),
                ),
            )
            if (request.reviewId != null) {
                questionReplies += 1
                return EditResult(
                    files = accepted,
                    preview = preview,
                    reviewId = request.reviewId,
                    writeTimestamp = request.writeTimestamp,
                    questions = emptyList(),
                )
            }
            val pending = question
            return if (pending != null) {
                EditResult(
                    files = emptyMap(),
                    preview = preview,
                    reviewId = "review-1",
                    writeTimestamp = "2026-01-16T10:00:00",
                    questions = listOf(pending),
                )
            } else {
                EditResult(
                    files = accepted,
                    preview = preview,
                    reviewId = "review-1",
                    writeTimestamp = "2026-01-16T10:00:00",
                    questions = emptyList(),
                )
            }
        }
    }

    private fun storeTree(root: File): Map<String, String> =
        java.nio.file.Files.walk(root.toPath())
            .filter { java.nio.file.Files.isRegularFile(it) }
            .toList()
            .associate { it.toString() to it.toFile().readText(Charsets.UTF_8) }

    private fun viewModel(
        coordinator: StoreCoordinator,
        bridge: FakeEditing,
    ): DayEditViewModel = DayEditViewModel(
        editing = bridge,
        store = coordinator,
        providedScope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
    )

    private fun seededStore(root: File): StoreCoordinator {
        val coordinator = StoreCoordinator(root)
        val existing = StoreCandidate()
        existing.put("config.json", "{\"schema_version\":1,\"defaults\":{\"time_increment_hours\":0.25}}")
        existing.put("leave_years/2026.json", editableLedger(2026, "2026-01-11"))
        assertTrue(
            runBlocking { coordinator.publish(existing, null, "base") } is PublishResult.Published,
        )
        return coordinator
    }

    @Test
    fun editDayReplacesOnlyTheReviewedGroupAndSaves() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val vm = viewModel(coordinator, FakeEditing())
        vm.begin(LocalDate.parse("2026-01-16"))
        vm.awaitIdle()

        val state = vm.state.value
        assertEquals(2026, state.year)
        assertEquals(2, state.groups.size)
        vm.onSelectGroup("annual", "used")
        vm.onHoursChanged("3.5")
        vm.onCommentChanged("Appointment \"quoted\"")
        vm.onPreview()
        vm.awaitIdle()

        val preview = vm.state.value.preview as EditPreview.Day
        assertEquals(listOf("20260116-001", "20260116-002"), preview.value.removedTransactionIds)
        assertEquals(3.0, preview.value.beforeHours, 0.0001)
        assertEquals(3.5, preview.value.afterHours, 0.0001)

        vm.onConfirm()
        vm.awaitIdle()

        assertTrue(vm.state.value.published)
        val files = (coordinator.open() as OpenResult.Ready).snapshot.files
        assertTrue(files.containsKey("leave_years/2026.json"))
        val ledger = JSONObject(files.getValue("leave_years/2026.json"))
        val rows = ledger.getJSONArray("transactions")
        val annualUsed = (0 until rows.length()).map { rows.getJSONObject(it) }
            .filter { it.optString("date") == "2026-01-16" && it.optString("category") == "annual" && it.optString("direction") == "used" }
        assertEquals(1, annualUsed.size)
        assertEquals(3.5, annualUsed[0].getDouble("hours"), 0.0001)
        assertEquals("Appointment \"quoted\"", annualUsed[0].optString("description"))
        // The sick row is untouched.
        val sick = (0 until rows.length()).map { rows.getJSONObject(it) }
            .first { it.optString("category") == "sick" }
        assertEquals(1.0, sick.getDouble("hours"), 0.0001)
    }

    @Test
    fun dayOptionsCarryTheSavedIncrementIntoTheHourHint() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val editing = FakeEditing().apply { increment = 0.5 }
        val vm = viewModel(coordinator, editing)
        vm.begin(LocalDate.parse("2026-01-16"))
        vm.awaitIdle()

        assertEquals(0.5, vm.state.value.incrementHours ?: 0.0, 0.0)
        // The saved config text rides along so the shared core resolves it.
        assertEquals(
            "{\"schema_version\":1,\"defaults\":{\"time_increment_hours\":0.25}}",
            editing.dayOptionConfigs.single(),
        )
    }

    @Test
    fun missingYearPresentsNoInventedHourHint() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val vm = viewModel(coordinator, FakeEditing())
        // January 10, 2027 lies outside the stored 2026 year: no options
        // load and no hint is invented.
        vm.begin(LocalDate.parse("2027-01-10"))
        vm.awaitIdle()

        assertTrue(vm.state.value.yearMissing)
        assertNull(vm.state.value.incrementHours)
    }

    @Test
    fun backPreservesTheDraftAndWritesNothing() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val before = storeTree(root)
        val vm = viewModel(coordinator, FakeEditing())
        vm.begin(LocalDate.parse("2026-01-16"))
        vm.awaitIdle()
        vm.onSelectGroup("annual", "used")
        vm.onHoursChanged("3.5")
        vm.onCommentChanged("Draft comment")
        vm.onPreview()
        vm.awaitIdle()
        vm.onBackToDraft()
        vm.awaitIdle()

        val state = vm.state.value
        assertEquals(DayEditStep.FORM, state.step)
        assertEquals("3.5", state.hoursText)
        assertEquals("Draft comment", state.comment)
        assertEquals(before, storeTree(root))
    }

    @Test
    fun clearingTheGroupRemovesTheRows() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val vm = viewModel(coordinator, FakeEditing())
        vm.begin(LocalDate.parse("2026-01-16"))
        vm.awaitIdle()
        vm.onSelectGroup("annual", "used")
        vm.onHoursChanged("0")
        vm.onPreview()
        vm.awaitIdle()

        val preview = vm.state.value.preview as EditPreview.Day
        assertEquals(2, preview.value.removedTransactionIds.size)
        assertTrue(preview.value.createdTransactionIds.isEmpty())
        vm.onConfirm()
        vm.awaitIdle()
        val ledger = JSONObject(
            (coordinator.open() as OpenResult.Ready).snapshot.files.getValue("leave_years/2026.json"),
        )
        val rows = ledger.getJSONArray("transactions")
        val annualUsed = (0 until rows.length()).map { rows.getJSONObject(it) }
            .filter { it.optString("category") == "annual" && it.optString("direction") == "used" }
        assertTrue(annualUsed.isEmpty())
    }

    @Test
    fun uncoveredDateOffersSetupAndPreservesTheDraft() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val vm = viewModel(coordinator, FakeEditing())
        vm.begin(LocalDate.parse("2027-02-01"))
        vm.awaitIdle()

        val state = vm.state.value
        assertTrue(state.yearMissing)
        assertNull(vm.state.value.year)
        val draft = vm.draft()
        assertNotNull(draft)
        assertEquals(LocalDate.parse("2027-02-01"), draft?.date)
    }

    @Test
    fun addEntryPublishesWithTheStoredDefaultStatus() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val vm = viewModel(coordinator, FakeEditing())
        vm.begin(LocalDate.parse("2026-01-18"), mode = EditMode.ADD)
        vm.awaitIdle()
        assertTrue(vm.state.value.groups.isEmpty())
        assertEquals(listOf("used"), vm.state.value.addDirections["fmla"])
        vm.onSelectGroup("fmla", "earned")
        assertNull(vm.state.value.selectedCategory)
        vm.onSelectGroup("sick", "used")
        vm.onHoursChanged("1")
        vm.onCommentChanged("Follow-up")
        vm.onPreview()
        vm.awaitIdle()

        val preview = vm.state.value.preview as EditPreview.Add
        assertEquals("sick", preview.value.category)
        assertEquals("planned", preview.value.status)
        vm.onConfirm()
        vm.awaitIdle()
        assertTrue(vm.state.value.published)
    }

    @Test
    fun addCategoryDefaultsToUseAndKeepsOneDirectionSelected() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val vm = viewModel(coordinator, FakeEditing())
        vm.begin(LocalDate.parse("2026-01-18"), mode = EditMode.ADD)
        vm.awaitIdle()

        // Picking a category selects Use by default (issue #78).
        vm.onSelectCategory("sick")
        assertEquals("sick", vm.state.value.selectedCategory)
        assertEquals("used", vm.state.value.selectedDirection)

        // One direction at a time: Earn replaces Use, never both.
        vm.onSelectGroup("sick", "earned")
        assertEquals("earned", vm.state.value.selectedDirection)

        // Use again replaces Earn.
        vm.onSelectGroup("sick", "used")
        assertEquals("used", vm.state.value.selectedDirection)

        // A category without Earn falls back to Use, keeping single-select.
        vm.onSelectGroup("sick", "earned")
        vm.onSelectCategory("fmla")
        assertEquals("fmla", vm.state.value.selectedCategory)
        assertEquals("used", vm.state.value.selectedDirection)

        // Selecting a category with a rejected direction clears nothing.
        vm.onSelectCategory("fmla")
        vm.onSelectGroup("fmla", "earned")
        assertEquals("fmla", vm.state.value.selectedCategory)
        assertEquals("used", vm.state.value.selectedDirection)
    }

    @Test
    fun addEntryUseOnlyCategoryDefaultsToUseAndRecordsUsed() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val editing = FakeEditing()
        val vm = viewModel(coordinator, editing)
        vm.begin(LocalDate.parse("2026-01-18"), mode = EditMode.ADD)
        vm.awaitIdle()

        // Use-only categories (holiday, admin, ...) offer exactly one
        // direction (issue #90): the registry marks them usage-tracking.
        assertEquals(listOf("used"), vm.state.value.addDirections["holiday"])
        assertEquals(listOf("used"), vm.state.value.addDirections["admin"])

        // Picking the category fixes the direction to Use; there is no
        // selector to confuse.
        vm.onSelectCategory("holiday")
        assertEquals("holiday", vm.state.value.selectedCategory)
        assertEquals("used", vm.state.value.selectedDirection)

        // A direction outside the category's single choice is rejected and
        // never replaces the fixed Use direction.
        vm.onSelectGroup("holiday", "earned")
        assertEquals("holiday", vm.state.value.selectedCategory)
        assertEquals("used", vm.state.value.selectedDirection)

        // The reviewed add and the saved ledger row carry "used".
        vm.onHoursChanged("8")
        vm.onPreview()
        vm.awaitIdle()
        val preview = vm.state.value.preview as EditPreview.Add
        assertEquals("holiday", preview.value.category)
        assertEquals("used", preview.value.direction)
        assertTrue(editing.requests.contains("add:holiday/used=8.0"))
        vm.onConfirm()
        vm.awaitIdle()
        assertTrue(vm.state.value.published)
        val files = (coordinator.open() as OpenResult.Ready).snapshot.files
        val ledger = JSONObject(files.getValue("leave_years/2026.json"))
        val rows = ledger.getJSONArray("transactions")
        val holiday = (0 until rows.length()).map { rows.getJSONObject(it) }.single {
            it.optString("category") == "holiday"
        }
        assertEquals("2026-01-18", holiday.optString("date"))
        assertEquals("used", holiday.optString("direction"))
        assertEquals(8.0, holiday.getDouble("hours"), 0.0001)
    }

    @Test
    fun addEntryOvertimeDefaultsToWorkedAndRecordsWorked() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val editing = FakeEditing()
        val vm = viewModel(coordinator, editing)
        vm.begin(LocalDate.parse("2026-01-18"), mode = EditMode.ADD)
        vm.awaitIdle()

        // Overtime is usage-tracking but is the one category recorded as
        // "worked" (issue #60), not "used".
        assertEquals(listOf("worked"), vm.state.value.addDirections["overtime"])

        // Picking overtime fixes the direction to Worked; no selector is
        // shown, and an out-of-range direction is rejected.
        vm.onSelectCategory("overtime")
        assertEquals("overtime", vm.state.value.selectedCategory)
        assertEquals("worked", vm.state.value.selectedDirection)
        vm.onSelectGroup("overtime", "used")
        assertEquals("worked", vm.state.value.selectedDirection)

        // The reviewed add and the saved ledger row carry "worked".
        vm.onHoursChanged("8")
        vm.onPreview()
        vm.awaitIdle()
        val preview = vm.state.value.preview as EditPreview.Add
        assertEquals("overtime", preview.value.category)
        assertEquals("worked", preview.value.direction)
        assertTrue(editing.requests.contains("add:overtime/worked=8.0"))
        vm.onConfirm()
        vm.awaitIdle()
        assertTrue(vm.state.value.published)
        val files = (coordinator.open() as OpenResult.Ready).snapshot.files
        val ledger = JSONObject(files.getValue("leave_years/2026.json"))
        val rows = ledger.getJSONArray("transactions")
        val overtime = (0 until rows.length()).map { rows.getJSONObject(it) }.single {
            it.optString("category") == "overtime"
        }
        assertEquals("2026-01-18", overtime.optString("date"))
        assertEquals("worked", overtime.optString("direction"))
        assertEquals(8.0, overtime.getDouble("hours"), 0.0001)
    }

    @Test
    fun mixedReviewHasNoPublishableFilesAndPreservesDraftOnReturn() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val editing = FakeEditing().apply { mixed = true }
        val vm = viewModel(coordinator, editing)
        vm.begin(LocalDate.parse("2026-01-16"), entryId = "entry-1")
        vm.awaitIdle()
        vm.onSelectGroup("annual", "used")
        vm.onHoursChanged("3.5")
        vm.onCommentChanged("Draft comment")
        vm.onPreview()
        vm.awaitIdle()

        val state = vm.state.value
        assertEquals(DayEditStep.REVIEW, state.step)
        val preview = state.preview as EditPreview.Mixed
        assertEquals(2, preview.value.rows.size)
        assertNull(state.previewedFiles)

        // Returning to the same back-stack entry keeps the review and draft.
        vm.begin(LocalDate.parse("2026-01-16"), entryId = "entry-1")
        vm.awaitIdle()
        assertEquals(DayEditStep.REVIEW, vm.state.value.step)
        assertEquals(2, (vm.state.value.preview as EditPreview.Mixed).value.rows.size)
        assertEquals("3.5", vm.state.value.hoursText)
        assertEquals("Draft comment", vm.state.value.comment)
        assertEquals("annual", vm.state.value.selectedCategory)
    }

    @Test
    fun returnFromChangedHistoryInvalidatesMixedReview() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val editing = FakeEditing().apply { mixed = true }
        val vm = viewModel(coordinator, editing)
        vm.begin(LocalDate.parse("2026-01-16"), entryId = "entry-1")
        vm.awaitIdle()
        vm.onSelectGroup("annual", "used")
        vm.onHoursChanged("3.5")
        vm.onCommentChanged("Draft comment")
        vm.onPreview()
        vm.awaitIdle()
        assertEquals(DayEditStep.REVIEW, vm.state.value.step)

        // A routed History correction changes the store generation.
        val base = (coordinator.open() as OpenResult.Ready).snapshot
        val ledger = JSONObject(base.files.getValue("leave_years/2026.json"))
        ledger.getJSONArray("transactions").getJSONObject(0).put("hours", 4.0)
        val candidate = StoreCandidate(base.files).put("leave_years/2026.json", ledger.toString())
        assertTrue(coordinator.publish(candidate, base.generationId, "history-correct") is PublishResult.Published)

        // Returning to the same entry invalidates the review but keeps the draft.
        vm.begin(LocalDate.parse("2026-01-16"), entryId = "entry-1")
        vm.awaitIdle()
        val returned = vm.state.value
        assertEquals(DayEditStep.FORM, returned.step)
        assertTrue(returned.reviewChanged)
        assertEquals("3.5", returned.hoursText)
        assertEquals("Draft comment", returned.comment)
        assertEquals("annual", returned.selectedCategory)
        assertEquals("used", returned.selectedDirection)
        assertNull(returned.preview)
    }

    @Test
    fun overlapDeclineKeepsDraft() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val before = storeTree(root)
        val editing = FakeEditing().apply {
            question = ParentalQuestion(
                code = "POSSIBLE_DUPLICATE_FMLA",
                field = "hours",
                message = "PPL already consumes FMLA. Confirm the manual FMLA is additional non-PPL use.",
                date = LocalDate.parse("2026-01-16"),
                transactionIds = listOf("20260116-010"),
            )
        }
        val vm = viewModel(coordinator, editing)
        vm.begin(LocalDate.parse("2026-01-16"), mode = EditMode.ADD)
        vm.awaitIdle()
        vm.onSelectGroup("fmla", "used")
        vm.onHoursChanged("4")
        vm.onPreview()
        vm.awaitIdle()

        val state = vm.state.value
        assertEquals(DayEditStep.REVIEW, state.step)
        assertEquals(1, state.questions.size)
        assertEquals("review-1", state.reviewId)
        assertTrue(state.previewedFiles?.isEmpty() == true)

        // The generic confirm never publishes around a pending question.
        vm.onConfirm()
        vm.awaitIdle()
        assertFalse(vm.state.value.published)
        assertEquals(0, editing.questionReplies)

        // Decline keeps the draft and writes nothing.
        vm.onBackToDraft()
        vm.awaitIdle()
        val declined = vm.state.value
        assertEquals(DayEditStep.FORM, declined.step)
        assertEquals("4", declined.hoursText)
        assertTrue(declined.questions.isEmpty())
        assertNull(declined.reviewId)
        assertEquals(before, storeTree(root))
    }

    @Test
    fun additionalFmlaYesPublishesOnce() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val editing = FakeEditing().apply {
            question = ParentalQuestion(
                code = "POSSIBLE_DUPLICATE_FMLA",
                field = "hours",
                message = "PPL already consumes FMLA. Confirm the manual FMLA is additional non-PPL use.",
                date = LocalDate.parse("2026-01-16"),
                transactionIds = listOf("20260116-009"),
            )
        }
        val vm = viewModel(coordinator, editing)
        vm.begin(LocalDate.parse("2026-01-16"), mode = EditMode.ADD)
        vm.awaitIdle()
        vm.onSelectGroup("fmla", "used")
        vm.onHoursChanged("4")
        vm.onPreview()
        vm.awaitIdle()

        vm.onConfirmAdditionalFmla()
        vm.awaitIdle()

        assertTrue(vm.state.value.published)
        assertEquals(1, editing.questionReplies)
        val files = (coordinator.open() as OpenResult.Ready).snapshot.files
        val ledger = JSONObject(files.getValue("leave_years/2026.json"))
        val rows = ledger.getJSONArray("transactions")
        val fmla = (0 until rows.length()).map { rows.getJSONObject(it) }
            .filter { it.optString("date") == "2026-01-16" && it.optString("category") == "fmla" }
        assertEquals(1, fmla.size)
        assertEquals(4.0, fmla[0].getDouble("hours"), 0.0001)
        // The unrelated annual and sick rows stay untouched.
        val annual = (0 until rows.length()).map { rows.getJSONObject(it) }
            .count { it.optString("category") == "annual" }
        assertEquals(2, annual)
    }

    @Test
    fun staleOrChangedDraftRequiresNewReview() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val editing = FakeEditing().apply {
            question = ParentalQuestion(
                code = "POSSIBLE_DUPLICATE_FMLA",
                field = "hours",
                message = "PPL already consumes FMLA. Confirm the manual FMLA is additional non-PPL use.",
                date = LocalDate.parse("2026-01-16"),
                transactionIds = listOf("20260116-009"),
            )
        }
        val vm = viewModel(coordinator, editing)
        vm.begin(LocalDate.parse("2026-01-16"), mode = EditMode.ADD)
        vm.awaitIdle()
        vm.onSelectGroup("fmla", "used")
        vm.onHoursChanged("4")
        vm.onPreview()
        vm.awaitIdle()
        assertEquals(1, vm.state.value.questions.size)

        // A draft edit invalidates the pending review and returns to the form.
        vm.onHoursChanged("5")
        assertEquals(DayEditStep.FORM, vm.state.value.step)
        assertNull(vm.state.value.reviewId)
        assertTrue(vm.state.value.questions.isEmpty())

        // Preview again, then advance the store generation behind the review.
        vm.onHoursChanged("4")
        vm.onPreview()
        vm.awaitIdle()
        assertEquals(1, vm.state.value.questions.size)
        val base = (coordinator.open() as OpenResult.Ready).snapshot
        val ledger = JSONObject(base.files.getValue("leave_years/2026.json"))
        ledger.getJSONArray("transactions").getJSONObject(0).put("hours", 4.5)
        val candidate = StoreCandidate(base.files).put("leave_years/2026.json", ledger.toString())
        assertTrue(coordinator.publish(candidate, base.generationId, "history-correct") is PublishResult.Published)

        // Yes cannot replay across the generation change: it stales and keeps the draft.
        vm.onConfirmAdditionalFmla()
        vm.awaitIdle()
        val staled = vm.state.value
        assertFalse(staled.published)
        assertTrue(staled.stale)
        assertEquals(DayEditStep.FORM, staled.step)
        assertTrue(staled.questions.isEmpty())
        assertNull(staled.reviewId)
        assertEquals(0, editing.questionReplies)
    }

    @Test
    fun hardBlockDoesNotPublish() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val before = storeTree(root)
        val editing = FakeEditing().apply {
            hardBlock = CoreError.Read("DUPLICATE_GRANT", "hours", "A dated PPL grant already exists for this date.")
        }
        val vm = viewModel(coordinator, editing)
        vm.begin(LocalDate.parse("2026-01-16"), mode = EditMode.ADD)
        vm.awaitIdle()
        vm.onSelectGroup("fmla", "used")
        vm.onHoursChanged("4")
        vm.onPreview()
        vm.awaitIdle()

        val state = vm.state.value
        assertEquals(DayEditStep.FORM, state.step)
        assertNotNull(state.error)
        assertEquals("DUPLICATE_GRANT", state.error?.code)
        assertNull(state.preview)
        assertNull(state.reviewId)
        assertEquals(before, storeTree(root))
    }

    @Test
    fun viewEntriesAndUntouchedRowsCarryTheStoredDescription() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        // Issue #100: give the second annual row and the sick row the
        // comments a user would have entered in the day edit flow.
        val snapshot = (coordinator.open() as OpenResult.Ready).snapshot
        val ledger = JSONObject(snapshot.files.getValue("leave_years/2026.json"))
        val rows = ledger.getJSONArray("transactions")
        for (index in 0 until rows.length()) {
            val row = rows.getJSONObject(index)
            when (row.getString("id")) {
                "20260116-002" -> row.put("description", "Payroll fix")
                "20260116-003" -> row.put("description", "Dental appointment")
            }
        }
        val candidate = StoreCandidate(snapshot.files).put("leave_years/2026.json", ledger.toString())
        assertTrue(coordinator.publish(candidate, snapshot.generationId, "comments") is PublishResult.Published)

        val vm = viewModel(coordinator, FakeEditing())
        vm.begin(LocalDate.parse("2026-01-16"))
        vm.awaitIdle()
        vm.onSelectGroup("annual", "used")

        // The untouched sick row carries its stored comment.
        val untouched = vm.state.value.untouchedRows.single()
        assertEquals("sick", untouched.category)
        assertEquals("Dental appointment", untouched.description)

        // The current group's entries carry theirs.
        vm.onViewEntries()
        val details = vm.state.value.entryDetails
        assertEquals(2, details.size)
        assertEquals(2.0, details[0].hours, 0.0001)
        assertEquals("approved", details[0].status)
        assertEquals("", details[0].description)
        assertEquals("Payroll fix", details[1].description)
    }

    private fun assertNull(value: Any?) {
        assertTrue(value == null)
    }
}
