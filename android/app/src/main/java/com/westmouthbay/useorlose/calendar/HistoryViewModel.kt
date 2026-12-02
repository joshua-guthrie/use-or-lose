package com.westmouthbay.useorlose.calendar

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.CorrectEntryRequest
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
    val correctedHours: String = "",
    val reason: String = "",
    val preview: EditPreview? = null,
    val previewedFiles: Map<String, String>? = null,
    val previewedBase: String? = null,
    val loading: Boolean = false,
    val error: CoreError? = null,
    val published: Boolean = false,
    val stale: Boolean = false,
)

/**
 * The Transactions history: an inclusive date range read through the shared
 * facade, per-row details, and single-row correction or deletion by the
 * internal id (never shown). Writes reuse the recompute + fingerprint
 * publish contract.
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

    private fun launchRead(block: suspend () -> Unit) {
        val job = scope.launch { block() }
        trackedJobs += job
        job.invokeOnCompletion { trackedJobs.remove(job) }
    }

    /** Test-only: wait for launched work to finish. */
    suspend fun awaitIdle() {
        while (true) {
            val pending = trackedJobs.toList()
            if (pending.isEmpty()) {
                return
            }
            pending.joinAll()
        }
    }

    private suspend fun snapshotOrNull(): StorageSnapshot? =
        (store.open() as? OpenResult.Ready)?.snapshot

    fun begin(start: LocalDate, end: LocalDate) {
        _state.update {
            HistoryUiState(start = start, end = end)
        }
        load(start, end)
    }

    /** The default range: the displayed month's first and last day. */
    fun beginForMonth(firstDay: LocalDate, lastDay: LocalDate) = begin(firstDay, lastDay)

    private fun load(start: LocalDate, end: LocalDate, review: HistoryUiState? = null) {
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
                        history.rows.firstOrNull { it.id == previous.id && it.year == previous.year && it.kind != "system" }
                    }
                    val selectionError = if (review != null && current == null) {
                        CoreError.Read("ENTRY_UNAVAILABLE", "transaction_id", "This entry is no longer editable in the selected range.")
                    } else {
                        null
                    }
                    _state.update {
                        it.copy(
                            rows = history.rows,
                            rowsBase = snapshot.generationId,
                            loading = false,
                            error = selectionError,
                            step = if (current != null) checkNotNull(review).step else HistoryStep.LIST,
                            selected = current,
                            preview = null,
                            previewedFiles = null,
                            stale = current != null,
                        )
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
        if (row.kind == "system") {
            return
        }
        changeSelection {
            it.copy(
                step = HistoryStep.CORRECT,
                correctedHours = BalancePresentation.formatHours(row.hours),
                reason = "",
                preview = null,
                previewedFiles = null,
                stale = false,
            )
        }
    }

    fun onOpenDelete() {
        val state = _state.value
        val row = state.selected ?: return
        if (row.kind == "system") {
            return
        }
        changeSelection {
            it.copy(step = HistoryStep.DELETE, preview = null, previewedFiles = null, stale = false)
        }
    }

    fun onCorrectedHoursChanged(value: String) = changeSelection { it.copy(correctedHours = value) }

    fun onReasonChanged(value: String) = changeSelection { it.copy(reason = value) }

    fun onBackToDetails() = changeSelection {
        it.copy(step = HistoryStep.DETAIL, preview = null, previewedFiles = null, stale = false, error = null)
    }

    private fun changeSelection(change: (HistoryUiState) -> HistoryUiState) {
        requestId++
        _state.update { change(it).copy(loading = false) }
    }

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
        if (state.reason.isBlank()) {
            _state.update {
                it.copy(error = CoreError.Read("INVALID_REQUEST", "reason", "A reason is required."))
            }
            return
        }
        applyReviewed(state, "correct") { year, row, ledger ->
            editing.previewCorrectEntry(
                CorrectEntryRequest(
                    year = year,
                    transactionId = row.id,
                    hours = hours,
                    reason = state.reason,
                    date = null,
                    category = null,
                    direction = null,
                    ledgerJson = ledger,
                ),
            )
        }
    }

    fun onDelete() {
        val state = _state.value
        if (state.step != HistoryStep.DELETE || state.loading) return
        applyReviewed(state, "delete") { year, row, ledger ->
            editing.previewDeleteEntry(DeleteEntryRequest(year, row.id, ledger))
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
        if (row.kind == "system" || state.published) return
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
                    _state.update { it.copy(loading = false, error = error.toCoreError()) }
                },
            )
        }
    }

    private fun refreshReview(state: HistoryUiState) {
        load(checkNotNull(state.start), checkNotNull(state.end), review = state)
    }

    /** Publish the recomputed files over the generation used to display the entry. */
    private suspend fun publishFiles(
        files: Map<String, String>,
        snapshot: StorageSnapshot,
        fingerprint: String,
        request: Int,
        reviewed: HistoryUiState,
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
            PublishResult.StaleBase -> refreshReview(reviewed)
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
