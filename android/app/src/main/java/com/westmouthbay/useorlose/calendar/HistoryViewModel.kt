package com.westmouthbay.useorlose.calendar

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.CorrectEntryRequest
import com.westmouthbay.useorlose.core.DeleteEntryPreview
import com.westmouthbay.useorlose.core.DeleteEntryRequest
import com.westmouthbay.useorlose.core.EditPreview
import com.westmouthbay.useorlose.core.EditResult
import com.westmouthbay.useorlose.core.EditingBridge
import com.westmouthbay.useorlose.core.EditingRead
import com.westmouthbay.useorlose.core.HistoryRow
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorageSnapshot
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.joinAll
import kotlinx.coroutines.launch
import java.time.LocalDate

/** The history steps, in order. */
enum class HistoryStep {
    LIST,
    DETAIL,
    CORRECT,
    DELETE,
}

data class HistoryUiState(
    val start: LocalDate? = null,
    val end: LocalDate? = null,
    val rows: List<HistoryRow> = emptyList(),
    val rowsBase: String? = null,
    val step: HistoryStep = HistoryStep.LIST,
    /** The selected row; its internal id is never displayed. */
    val selected: HistoryRow? = null,
    /** True when opened for one entry from the day editor (no detail step). */
    val directEntry: Boolean = false,
    val correctedHours: String = "",
    val correctedDate: String = "",
    val correctedDateError: String? = null,
    val dateEdited: Boolean = false,
    val correctedDirection: String = "",
    val directionEdited: Boolean = false,
    val directionChoices: List<String> = emptyList(),
    val reason: String = "",
    val preview: EditPreview? = null,
    val previewedFiles: Map<String, String>? = null,
    val previewedBase: String? = null,
    /** True when the delete preview could not compute both balances. */
    val deleteBalanceUnavailable: Boolean = false,
    val loading: Boolean = false,
    val error: CoreError? = null,
    val published: Boolean = false,
    val stale: Boolean = false,
)

/**
 * The Transactions history: an inclusive date range read through the shared
 * facade, per-row details, and single-row correction or deletion by the
 * internal id (never shown). Writes reuse the recompute + fingerprint
 * publish contract. Correction edits hours, an in-year date, the direction
 * and one reason (which becomes the stored comment); deletion first previews
 * the reviewed post-delete balances at two cutoffs and then publishes the
 * exact previewed files over the reviewed generation.
 */
class HistoryViewModel(
    private val bridge: com.westmouthbay.useorlose.core.CoreRead,
    private val editing: EditingRead,
    private val store: StoreCoordinator,
    private val providedScope: CoroutineScope? = null,
) : ViewModel() {

    private val scope: CoroutineScope by lazy { providedScope ?: viewModelScope }

    private val _state = MutableStateFlow(HistoryUiState())
    val state: StateFlow<HistoryUiState> = _state.asStateFlow()

    private val trackedJobs = java.util.Collections.synchronizedList(mutableListOf<Job>())
    private var requestId = 0

    /** The back-stack entry identity the current session was started for. */
    private var entryId: Any? = null

    private fun launchRead(block: suspend () -> Unit) {
        val job = scope.launch { block() }
        trackedJobs += job
        job.invokeOnCompletion { trackedJobs.remove(job) }
    }

    /** Test-only: wait for launched work to finish. */
    suspend fun awaitIdle() {
        while (true) {
            // Copy under the list's own lock: the completion callback can
            // remove a job at any moment, and Kotlin's toList() fast path
            // (size == 1 -> get(0)) races with the removal and throws
            // IndexOutOfBoundsException on an empty list.
            val pending = synchronized(trackedJobs) { trackedJobs.toList() }
            if (pending.isEmpty()) {
                return
            }
            pending.joinAll()
        }
    }

    private suspend fun snapshotOrNull(): StorageSnapshot? =
        (store.open() as? OpenResult.Ready)?.snapshot

    fun begin(start: LocalDate, end: LocalDate) {
        entryId = null
        _state.update {
            HistoryUiState(start = start, end = end, directEntry = false)
        }
        load(start, end)
    }

    /** The default range: the displayed month's first and last day. */
    fun beginForMonth(firstDay: LocalDate, lastDay: LocalDate) = begin(firstDay, lastDay)

    /**
     * Open the correction form for one entry (the day editor's mixed-review
     * route). Loads the anchor month from one verified snapshot, selects the
     * exact row by stored year + id, and opens CORRECT directly. A missing,
     * protected or ineligible row shows the loaded month list instead.
     * Returning to the same back-stack entry keeps the live draft and the
     * reviewed generation (rotation/return never resets them).
     */
    fun beginForEntry(year: Int, transactionId: String, anchorDate: LocalDate, entryId: Any? = null) {
        if (entryId != null && entryId == this.entryId) {
            return
        }
        this.entryId = entryId
        val start = anchorDate.withDayOfMonth(1)
        val end = anchorDate.withDayOfMonth(anchorDate.lengthOfMonth())
        val request = ++requestId
        _state.update {
            HistoryUiState(start = start, end = end, directEntry = true, loading = true, error = null)
        }
        launchRead {
            val snapshot = snapshotOrNull()
            if (request != requestId) return@launchRead
            if (snapshot == null) {
                _state.update {
                    it.copy(
                        loading = false,
                        error = CoreError.Read(
                            "STORE_UNAVAILABLE",
                            "store",
                            "The existing data needs review before history can be shown.",
                        ),
                    )
                }
                return@launchRead
            }
            val result = runCatching { bridge.history(snapshot, start, end, start) }
            if (request != requestId) return@launchRead
            result.fold(
                onSuccess = { history ->
                    val match = history.rows.firstOrNull { it.year == year && it.id == transactionId }
                    val eligible = match != null && match.kind == "ordinary" && match.editable
                    if (eligible) {
                        val row = checkNotNull(match)
                        _state.update {
                            it.copy(
                                rows = history.rows,
                                rowsBase = snapshot.generationId,
                                loading = false,
                                error = null,
                                step = HistoryStep.CORRECT,
                                selected = row,
                                stale = false,
                                correctedHours = BalancePresentation.formatHours(row.hours),
                                correctedDate = row.date.toString(),
                                correctedDateError = null,
                                dateEdited = false,
                                correctedDirection = row.direction.orEmpty(),
                                directionEdited = false,
                                reason = "",
                                preview = null,
                                previewedFiles = null,
                            )
                        }
                        loadDirectionChoices(row)
                    } else {
                        _state.update {
                            it.copy(
                                rows = history.rows,
                                rowsBase = snapshot.generationId,
                                loading = false,
                                step = HistoryStep.LIST,
                                selected = null,
                                error = CoreError.Read(
                                    "ENTRY_UNAVAILABLE",
                                    "transaction_id",
                                    "This entry is no longer editable in the selected range.",
                                ),
                            )
                        }
                    }
                },
                onFailure = { error ->
                    _state.update { it.copy(loading = false, error = error.toCoreError()) }
                },
            )
        }
    }

    private fun load(start: LocalDate, end: LocalDate, review: HistoryUiState? = null, afterRefresh: (HistoryUiState) -> Unit = {}) {
        val request = ++requestId
        _state.update { it.copy(start = start, end = end, loading = true, error = null) }
        launchRead {
            val snapshot = snapshotOrNull()
            if (request != requestId) return@launchRead
            if (snapshot == null) {
                _state.update {
                    it.copy(
                        loading = false,
                        error = CoreError.Read(
                            "STORE_UNAVAILABLE",
                            "store",
                            "The existing data needs review before history can be shown.",
                        ),
                    )
                }
                return@launchRead
            }
            val result = runCatching { bridge.history(snapshot, start, end, start) }
            if (request != requestId) return@launchRead
            result.fold(
                onSuccess = { history ->
                    val current = review?.selected?.let { previous ->
                        history.rows.firstOrNull { it.id == previous.id && it.year == previous.year }
                    }
                    val selectionError = if (review != null && current == null) {
                        CoreError.Read("ENTRY_UNAVAILABLE", "transaction_id", "This entry is no longer editable in the selected range.")
                    } else {
                        null
                    }
                    _state.update {
                        val refreshed = it.copy(
                            rows = history.rows,
                            rowsBase = snapshot.generationId,
                            loading = false,
                            error = selectionError,
                            step = if (current != null) checkNotNull(review).step else HistoryStep.LIST,
                            selected = current,
                            preview = null,
                            previewedFiles = null,
                            deleteBalanceUnavailable = false,
                            stale = current != null,
                        )
                        // Refresh the untouched prefills from the freshly
                        // selected row; keep user-edited fields for review.
                        if (current != null) {
                            refreshed.copy(
                                correctedDate = if (refreshed.dateEdited) refreshed.correctedDate else current.date.toString(),
                                correctedDateError = null,
                                correctedDirection = if (refreshed.directionEdited) {
                                    refreshed.correctedDirection
                                } else {
                                    current.direction.orEmpty()
                                },
                            )
                        } else {
                            refreshed
                        }
                    }
                    afterRefresh(_state.value)
                    // The direction choices are bound to the reviewed row's
                    // generation; a stale refresh reloads them with the row.
                    if (current != null && review != null && _state.value.step == HistoryStep.CORRECT) {
                        loadDirectionChoices(current)
                    }
                },
                onFailure = { error ->
                    _state.update { it.copy(loading = false, error = error.toCoreError()) }
                },
            )
        }
    }

    fun onRangeChanged(start: LocalDate, end: LocalDate) = load(start, end)

    fun onSelectRow(row: HistoryRow) {
        val state = _state.value
        if (state.loading || row !in state.rows) return
        changeSelection {
            it.copy(step = HistoryStep.DETAIL, selected = row, preview = null, previewedFiles = null, stale = false, error = null)
        }
    }

    fun onBackToList() = changeSelection {
        it.copy(step = HistoryStep.LIST, selected = null, preview = null, previewedFiles = null, stale = false, error = null)
    }

    fun onOpenCorrect() {
        val state = _state.value
        val row = state.selected ?: return
        if (row.kind != "ordinary" || !row.editable) {
            return
        }
        changeSelection {
            it.copy(
                step = HistoryStep.CORRECT,
                correctedHours = BalancePresentation.formatHours(row.hours),
                correctedDate = row.date.toString(),
                correctedDateError = null,
                dateEdited = false,
                correctedDirection = row.direction.orEmpty(),
                directionEdited = false,
                reason = "",
                preview = null,
                previewedFiles = null,
                stale = false,
            )
        }
        loadDirectionChoices(row)
    }

    /** The approved direction choices for the selected row, from the Python adapter. */
    private fun loadDirectionChoices(row: HistoryRow) {
        val year = row.year ?: return
        val request = ++requestId
        launchRead {
            val snapshot = snapshotOrNull() ?: return@launchRead
            if (request != requestId) return@launchRead
            val ledger = snapshot.files["leave_years/$year.json"] ?: return@launchRead
            val choices = runCatching { editing.correctOptions(year, row.id, ledger) }
                .getOrDefault(listOf(row.direction.orEmpty()).filter { it.isNotBlank() })
            if (request != requestId) return@launchRead
            _state.update { it.copy(directionChoices = choices) }
        }
    }

    fun onOpenDelete() {
        val state = _state.value
        val row = state.selected ?: return
        if (row.kind != "ordinary" || !row.editable) {
            return
        }
        changeSelection {
            it.copy(step = HistoryStep.DELETE, preview = null, previewedFiles = null, stale = false, error = null, loading = true)
        }
        prepareDeletePreview(_state.value)
    }

    /** Compute the reviewed post-delete balances from the current generation. */
    private fun prepareDeletePreview(state: HistoryUiState) {
        val row = state.selected ?: return
        val year = row.year ?: return
        val request = ++requestId
        _state.update { it.copy(loading = true, error = null) }
        launchRead {
            val snapshot = snapshotOrNull()
            if (request != requestId) return@launchRead
            if (snapshot == null) {
                _state.update {
                    it.copy(
                        loading = false,
                        error = CoreError.Read("STORE_UNAVAILABLE", "store", "The store cannot be read."),
                    )
                }
                return@launchRead
            }
            if (snapshot.generationId != state.rowsBase) {
                refreshReviewThen(state) { refreshed -> prepareDeletePreview(refreshed) }
                return@launchRead
            }
            val ledger = snapshot.files["leave_years/$year.json"]
                ?: run {
                    _state.update {
                        it.copy(
                            loading = false,
                            error = CoreError.Read("LEAVE_YEAR_NOT_FOUND", "year", "The leave year is missing."),
                        )
                    }
                    return@launchRead
                }
            val result = runCatching {
                editing.previewDeleteEntry(
                    DeleteEntryRequest(year, row.id, ledger, snapshot.files),
                )
            }
            if (request != requestId) return@launchRead
            result.fold(
                onSuccess = { editResult ->
                    val preview = editResult.preview as? EditPreview.Delete
                    val unavailable = preview == null ||
                        preview.value.entryDateBalanceHours == null ||
                        preview.value.yearEndBalanceHours == null
                    _state.update {
                        it.copy(
                            loading = false,
                            error = null,
                            preview = preview,
                            previewedFiles = editResult.files,
                            previewedBase = snapshot.generationId,
                            deleteBalanceUnavailable = unavailable,
                        )
                    }
                },
                onFailure = { error ->
                    _state.update {
                        it.copy(
                            loading = false,
                            error = error.toCoreError(),
                            preview = null,
                            previewedFiles = null,
                            previewedBase = null,
                            deleteBalanceUnavailable = false,
                        )
                    }
                },
            )
        }
    }

    fun onCorrectedHoursChanged(value: String) = changeSelection { it.copy(correctedHours = value) }

    fun onCorrectedDateChanged(value: String) = changeSelection {
        it.copy(correctedDate = value, correctedDateError = null, dateEdited = true)
    }

    fun onCorrectedDirectionChanged(value: String) = changeSelection {
        it.copy(correctedDirection = value, directionEdited = true)
    }

    fun onReasonChanged(value: String) = changeSelection { it.copy(reason = value) }

    fun onBackToDetails() = changeSelection {
        it.copy(step = HistoryStep.DETAIL, preview = null, previewedFiles = null, stale = false, error = null)
    }

    private fun changeSelection(change: (HistoryUiState) -> HistoryUiState) {
        requestId++
        _state.update { change(it).copy(loading = false) }
    }

    private val ISO_DATE = Regex("""\d{4}-\d{2}-\d{2}""")

    /** Save one correction against the store generation used to display the entry. */
    fun onSaveCorrection() {
        val state = _state.value
        if (state.step != HistoryStep.CORRECT || state.loading) return
        val hours = state.correctedHours.trim().toDoubleOrNull()
        if (hours == null || !hours.isFinite() || hours < 0) {
            _state.update {
                it.copy(error = CoreError.Read("INVALID_HOURS", "hours", "Enter valid nonnegative hours."))
            }
            return
        }
        val row = state.selected ?: return
        val requestedDate = state.correctedDate.trim()
        val date = when {
            // An explicit blank date is rejected rather than read as
            // "unchanged" (I09-R3-D2-01).
            requestedDate.isBlank() -> {
                _state.update {
                    it.copy(
                        correctedDateError = "Enter a valid date in YYYY-MM-DD format.",
                        error = null,
                    )
                }
                return
            }
            requestedDate != row.date.toString() -> {
                if (!ISO_DATE.matches(requestedDate) || runCatching { LocalDate.parse(requestedDate) }.isFailure) {
                    _state.update {
                        it.copy(
                            correctedDateError = "Enter a valid date in YYYY-MM-DD format.",
                            error = null,
                        )
                    }
                    return
                }
                requestedDate
            }
            else -> null
        }
        val direction = state.correctedDirection.takeIf { it.isNotBlank() && it != row.direction }
        // The I12-01 portable parental write guard: PPL and FMLA date and
        // direction changes stay locked in the form as well as the bridge.
        if (row.category in setOf("ppl", "fmla")) {
            if (date != null || direction != null) {
                _state.update {
                    it.copy(
                        error = CoreError.Read(
                            "PARENTAL_FIELD_LOCKED",
                            "date",
                            "PPL and FMLA dates and directions cannot be changed here yet.",
                        ),
                    )
                }
                return
            }
        } else if (state.directionEdited && direction != null && direction !in state.directionChoices) {
            // The choices are bound to the reviewed row's generation; a
            // direction outside the reloaded choices needs fresh review.
            _state.update {
                it.copy(
                    error = CoreError.Read(
                        "INVALID_DIRECTION",
                        "direction",
                        "This direction is not available for this entry.",
                    ),
                )
            }
            return
        }
        if (state.reason.isBlank()) {
            _state.update {
                it.copy(error = CoreError.Read("INVALID_REQUEST", "reason", "A reason is required."))
            }
            return
        }
        applyReviewed(state, "correct") { year, currentRow, ledger ->
            editing.previewCorrectEntry(
                CorrectEntryRequest(
                    year = year,
                    transactionId = currentRow.id,
                    hours = hours,
                    reason = state.reason,
                    date = date,
                    category = null,
                    direction = direction,
                    ledgerJson = ledger,
                ),
            )
        }
    }

    /**
     * Publish the reviewed delete: the exact previewed files over the
     * previewed generation. A changed generation refreshes the row and
     * prepares a fresh preview instead of writing.
     */
    fun onDelete() {
        val state = _state.value
        if (state.step != HistoryStep.DELETE || state.loading || state.published) return
        if (state.deleteBalanceUnavailable) return
        val files = state.previewedFiles ?: return
        val base = state.previewedBase ?: return
        val row = state.selected ?: return
        val request = ++requestId
        _state.update { it.copy(loading = true, error = null) }
        launchRead {
            val snapshot = snapshotOrNull()
            if (request != requestId) return@launchRead
            if (snapshot == null) {
                _state.update {
                    it.copy(
                        loading = false,
                        error = CoreError.Read("STORE_UNAVAILABLE", "store", "The store cannot be read."),
                    )
                }
                return@launchRead
            }
            if (snapshot.generationId != base) {
                refreshReviewThen(state) { refreshed -> prepareDeletePreview(refreshed) }
                return@launchRead
            }
            publishFiles(
                files,
                snapshot,
                "history:delete:${row.id}",
                request,
                state,
                onStale = { refreshed -> prepareDeletePreview(refreshed) },
            )
        }
    }

    private fun applyReviewed(
        state: HistoryUiState,
        operation: String,
        plan: suspend (Int, HistoryRow, String) -> EditResult,
    ) {
        val row = state.selected ?: return
        val year = row.year ?: return
        val base = state.rowsBase ?: return
        if (row.kind != "ordinary" || !row.editable || state.published) return
        val request = ++requestId
        _state.update { it.copy(loading = true, error = null) }
        launchRead {
            val snapshot = snapshotOrNull()
            if (request != requestId) return@launchRead
            if (snapshot == null) {
                _state.update {
                    it.copy(
                        loading = false,
                        error = CoreError.Read("STORE_UNAVAILABLE", "store", "The store cannot be read."),
                    )
                }
                return@launchRead
            }
            if (snapshot.generationId != base) {
                refreshReview(state)
                return@launchRead
            }
            val ledger = snapshot.files["leave_years/$year.json"]
                ?: run {
                    _state.update {
                        it.copy(
                            loading = false,
                            error = CoreError.Read("LEAVE_YEAR_NOT_FOUND", "year", "The leave year is missing."),
                        )
                    }
                    return@launchRead
                }
            val result = runCatching { plan(year, row, ledger) }
            if (request != requestId) return@launchRead
            result.fold(
                onSuccess = { editResult ->
                    publishFiles(editResult.files, snapshot, "history:$operation:${row.id}", request, state)
                },
                onFailure = { error ->
                    showWriteFailure(error.toCoreError())
                },
            )
        }
    }

    /**
     * Route a write failure to its field. Shared-core date rejections land
     * on the date input without the machine-code prefix; everything else
     * keeps the general error line.
     */
    private fun showWriteFailure(coreError: CoreError) {
        _state.update {
            if (coreError is CoreError.Read && coreError.field == "date") {
                it.copy(loading = false, error = null, correctedDateError = coreError.messageWithoutCode())
            } else {
                it.copy(loading = false, error = coreError)
            }
        }
    }

    private fun CoreError.messageWithoutCode(): String =
        message?.removePrefix("$code: ")?.takeIf { it.isNotBlank() } ?: message.orEmpty()

    private fun refreshReview(state: HistoryUiState) {
        load(checkNotNull(state.start), checkNotNull(state.end), review = state)
    }

    private fun refreshReviewThen(state: HistoryUiState, then: (HistoryUiState) -> Unit) {
        load(checkNotNull(state.start), checkNotNull(state.end), review = state, afterRefresh = then)
    }

    /** Publish the reviewed files over the generation used to display the entry. */
    private suspend fun publishFiles(
        files: Map<String, String>,
        snapshot: StorageSnapshot,
        fingerprint: String,
        request: Int,
        reviewed: HistoryUiState,
        onStale: (HistoryUiState) -> Unit = { refreshed -> refreshReview(refreshed) },
    ) {
        val candidate = StoreCandidate(snapshot.files)
        for ((name, text) in files) {
            candidate.put(name, text)
        }
        val published = store.publish(
            candidate,
            expectedBase = snapshot.generationId,
            fingerprint = fingerprint,
        )
        if (request != requestId) return
        when (published) {
            is PublishResult.Published -> _state.update {
                it.copy(loading = false, published = true, error = null, stale = false)
            }
            PublishResult.StaleBase -> {
                val staleState = _state.value.copy(loading = false, stale = true)
                _state.update { staleState }
                onStale(staleState)
            }
            is PublishResult.Rejected -> _state.update {
                it.copy(
                    loading = false,
                    error = CoreError.Read(
                        "REJECTED",
                        "store",
                        published.issues.joinToString("; ") { it.message },
                    ),
                )
            }
            is PublishResult.Failed -> _state.update {
                it.copy(
                    loading = false,
                    error = CoreError.Unexpected("Store publish failed: ${published.reason}"),
                )
            }
        }
    }

    private fun Throwable.toCoreError(): CoreError = when (this) {
        is CoreError -> this
        else -> CoreError.Unexpected(message ?: javaClass.simpleName, this)
    }

    companion object {
        fun factory(dependencies: AppDependencies): ViewModelProvider.Factory = viewModelFactory {
            initializer {
                HistoryViewModel(
                    bridge = dependencies.bridge,
                    editing = EditingBridge(),
                    store = dependencies.store,
                )
            }
        }
    }
}
