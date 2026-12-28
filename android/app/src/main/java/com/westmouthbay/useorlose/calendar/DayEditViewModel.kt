package com.westmouthbay.useorlose.calendar

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.westmouthbay.useorlose.core.AddEntryRequest
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.DayEditorRow
import com.westmouthbay.useorlose.core.EditDayRequest
import com.westmouthbay.useorlose.core.EditPreview
import com.westmouthbay.useorlose.core.EditingBridge
import com.westmouthbay.useorlose.core.EditingRead
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.joinAll
import kotlinx.coroutines.launch
import java.time.LocalDate

/**
 * Owns the day editor: the group selector, the hours/comment form, the
 * preview with the exact replaced and created IDs, and the single confirmed
 * publish through the I04 writer. Preview, cancel and back write nothing;
 * a stale base forces a fresh preview and a new confirmation. When the
 * tapped date is uncovered, the editor hands off to setup and resumes with
 * its draft afterwards (T-CAL-YEAR-02).
 */
class DayEditViewModel(
    private val editing: EditingRead,
    private val store: StoreCoordinator,
    private val providedScope: CoroutineScope? = null,
) : ViewModel() {

    private val scope: CoroutineScope by lazy { providedScope ?: viewModelScope }

    private val _state = MutableStateFlow(DayEditUiState())
    val state: StateFlow<DayEditUiState> = _state.asStateFlow()

    private val trackedJobs = java.util.Collections.synchronizedList(mutableListOf<Job>())
    private var beginRequestId = 0

    /** The back-stack entry identity the editor was started for. */
    private var entryId: Any? = null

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

    private suspend fun snapshotOrNull(): com.westmouthbay.useorlose.storage.StorageSnapshot? =
        (store.open() as? OpenResult.Ready)?.snapshot

    /**
     * Enter the editor for a date. When [draft] is present (a resume after
     * setup), the draft values are restored. [entryId] is the back-stack
     * entry identity: returning to the same entry refreshes the review
     * instead of resetting the editor, so a routed History correction never
     * loses the draft.
     */
    fun begin(date: LocalDate, draft: EditorDraft? = null, mode: EditMode? = null, entryId: Any? = null) {
        if (entryId != null && entryId == this.entryId) {
            refreshReturnedReview()
            return
        }
        this.entryId = entryId
        val requestId = ++beginRequestId
        _state.update {
            DayEditUiState(
                date = date,
                mode = mode ?: draft?.mode ?: EditMode.EDIT,
                selectedCategory = draft?.category?.takeIf { it.isNotBlank() },
                selectedDirection = draft?.direction?.takeIf { it.isNotBlank() },
                hoursText = draft?.hoursText ?: "",
                comment = draft?.comment ?: "",
            )
        }
        loadDay(date, requestId)
    }

    /**
     * After a return to the same editor entry: keep the mixed review when
     * the generation is unchanged; otherwise reload the day with the draft
     * intact and ask for a new review.
     */
    fun refreshReturnedReview() {
        val state = _state.value
        if (state.step != DayEditStep.REVIEW || state.preview !is EditPreview.Mixed) {
            return
        }
        val date = state.date ?: return
        val requestId = ++beginRequestId
        launchRead {
            val snapshot = snapshotOrNull()
            if (requestId != beginRequestId) return@launchRead
            if (snapshot == null || snapshot.generationId == state.previewedBase) {
                return@launchRead
            }
            val selected = state.selectedCategory
            val direction = state.selectedDirection
            loadDay(
                date,
                requestId,
                afterLoad = {
                    val updated = _state.value
                    val keptGroup = selected != null && direction != null &&
                        updated.groups.any { it.category == selected && it.direction == direction }
                    _state.update {
                        it.copy(
                            step = DayEditStep.FORM,
                            preview = null,
                            previewedFiles = null,
                            previewedBase = null,
                            reviewChanged = true,
                            selectedCategory = if (keptGroup) selected else it.selectedCategory,
                            selectedDirection = if (keptGroup) direction else it.selectedDirection,
                        )
                    }
                },
            )
        }
    }

    private fun loadDay(date: LocalDate, requestId: Int, afterLoad: () -> Unit = {}) {
        launchRead {
            val snapshot = snapshotOrNull()
            if (requestId != beginRequestId) return@launchRead
            if (snapshot == null) {
                _state.update {
                    it.copy(
                        error = CoreError.Read(
                            "STORE_UNAVAILABLE",
                            "store",
                            "The existing data needs review before a day can be edited.",
                        ),
                    )
                }
                return@launchRead
            }
            val years = parseYearMetadata(snapshot)
            val year = years.values
                .firstOrNull { !date.isBefore(it.start) && !date.isAfter(it.end) }
                ?.year
            val configJson = snapshot.files["config.json"]
            val result = runCatching {
                year?.let {
                    editing.dayOptions(
                        it,
                        date,
                        snapshot.files.getValue("leave_years/$it.json"),
                        configJson,
                    )
                }
            }
            if (requestId != beginRequestId) return@launchRead
            val options = result.getOrNull()
            _state.update {
                it.copy(
                    year = year,
                    groups = editableGroups(options?.rows.orEmpty()),
                    addDirections = options?.choices.orEmpty(),
                    dayRows = options?.rows.orEmpty(),
                    // The hour hint comes from the shared defaults; without
                    // loaded options (missing year or an error) there is no
                    // invented hint.
                    incrementHours = options?.timeIncrementHours,
                    error = result.exceptionOrNull()?.toCoreError(),
                )
            }
            afterLoad()
        }
    }

    /** Show the current group's rows (a read-only list; I09 links here later). */
    fun onViewEntries() {
        val state = _state.value
        val category = state.selectedCategory ?: return
        val direction = state.selectedDirection ?: return
        val details = state.dayRows.filter { it.editable && it.category == category && it.direction == direction }
            .map { EntryDetail(hours = it.hours, status = it.status, description = it.description) }
        _state.update { it.copy(entryDetails = details) }
    }

    /** The editable ordinary groups on one date, from the stored ledger. */
    private fun editableGroups(rows: List<DayEditorRow>): List<EditGroup> = rows.filter { it.editable }
        .groupBy { it.category to it.direction }
        .map { (key, grouped) -> EditGroup(key.first, key.second, grouped.sumOf { it.hours }, grouped.size) }
        .sortedWith(compareBy({ it.category }, { it.direction }))

    fun onSelectGroup(category: String, direction: String) {
        val state = _state.value
        val allowed = when (state.mode) {
            EditMode.ADD -> direction in state.addDirections[category].orEmpty()
            EditMode.EDIT -> state.groups.any { it.category == category && it.direction == direction }
        }
        if (!allowed) return
        _state.update {
            it.copy(
                selectedCategory = category,
                selectedDirection = direction,
                step = DayEditStep.FORM,
                preview = null,
                previewedFiles = null,
                reviewId = null,
                writeTimestamp = null,
                questions = emptyList(),
                error = null,
                stale = false,
                reviewChanged = false,
                entryDetails = emptyList(),
            )
        }
    }

    /**
     * Pick the leave category on the add form. The direction defaults to
     * Use when the current selection is not allowed for the category
     * (issue #78: one direction at a time, Use by default).
     */
    fun onSelectCategory(category: String) {
        val state = _state.value
        val allowed = state.addDirections[category].orEmpty()
        if (allowed.isEmpty()) return
        val direction = state.selectedDirection?.takeIf { it in allowed }
            ?: allowed.firstOrNull { it == "used" }
            ?: allowed.first()
        onSelectGroup(category, direction)
    }

    fun onHoursChanged(value: String) = _state.update {
        val updated = it.copy(hoursText = value)
        if (it.reviewId == null) updated
        else updated.copy(reviewId = null, writeTimestamp = null, questions = emptyList(), preview = null, previewedFiles = null, step = DayEditStep.FORM)
    }

    fun onCommentChanged(value: String) = _state.update {
        val updated = it.copy(comment = value)
        if (it.reviewId == null) updated
        else updated.copy(reviewId = null, writeTimestamp = null, questions = emptyList(), preview = null, previewedFiles = null, step = DayEditStep.FORM)
    }

    fun onBackToDraft() = _state.update {
        it.copy(
            step = DayEditStep.FORM,
            preview = null,
            previewedFiles = null,
            reviewId = null,
            writeTimestamp = null,
            questions = emptyList(),
            error = null,
            stale = false,
            reviewChanged = false,
        )
    }

    /**
     * Cancel the form (issue #119): discard every draft value — the picked
     * category and direction, the typed hours and comment, the shown entry
     * details and any review state — so nothing half-entered survives a
     * reopen. The caller then pops back to the day screen. Nothing is
     * written to the store.
     */
    fun onCancel() = _state.update {
        it.copy(
            step = DayEditStep.FORM,
            selectedCategory = null,
            selectedDirection = null,
            hoursText = "",
            comment = "",
            entryDetails = emptyList(),
            preview = null,
            previewedFiles = null,
            previewedBase = null,
            reviewId = null,
            writeTimestamp = null,
            questions = emptyList(),
            loading = false,
            error = null,
            stale = false,
            reviewChanged = false,
        )
    }

    fun onPreview() {
        val state = _state.value
        val date = state.date ?: return
        val year = state.year ?: return
        val hours = state.hoursText.trim().toDoubleOrNull()
        if (state.mode == EditMode.EDIT) {
            val category = state.selectedCategory ?: return
            val direction = state.selectedDirection ?: return
            if (hours == null || !hours.isFinite() || hours < 0) {
                _state.update {
                    it.copy(error = CoreError.Read("INVALID_HOURS", "hours", "Enter valid nonnegative hours."))
                }
                return
            }
            _state.update { it.copy(loading = true, error = null) }
            launchRead {
                val snapshot = snapshotOrNull()
                if (snapshot == null) {
                    _state.update {
                        it.copy(
                            loading = false,
                            error = CoreError.Read("STORE_UNAVAILABLE", "store", "The store cannot be read."),
                        )
                    }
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
                    val options = editing.dayOptions(year, date, ledger, snapshot.files["config.json"])
                    val preview = editing.previewEditDay(
                        EditDayRequest(
                            year = year,
                            date = date,
                            category = category,
                            direction = direction,
                            hours = hours,
                            comment = state.comment.takeIf { it.isNotBlank() },
                            files = snapshot.files,
                        ),
                    )
                    options.rows to preview
                }
                result.fold(
                    onSuccess = { (rows, editResult) ->
                        when (editResult.preview) {
                            is EditPreview.Mixed -> _state.update {
                                it.copy(
                                    loading = false,
                                    step = DayEditStep.REVIEW,
                                    preview = editResult.preview,
                                    previewedFiles = null,
                                    previewedBase = snapshot.generationId,
                                    reviewId = null,
                                    writeTimestamp = null,
                                    questions = emptyList(),
                                    dayRows = rows,
                                    groups = editableGroups(rows),
                                    reviewChanged = false,
                                    error = null,
                                )
                            }
                            else -> _state.update {
                                it.copy(
                                    step = DayEditStep.REVIEW,
                                    preview = editResult.preview,
                                    previewedFiles = editResult.files,
                                    previewedBase = snapshot.generationId,
                                    reviewId = editResult.reviewId,
                                    writeTimestamp = editResult.writeTimestamp,
                                    questions = editResult.questions,
                                    dayRows = rows,
                                    groups = editableGroups(rows),
                                    loading = false,
                                    error = null,
                                )
                            }
                        }
                    },
                    onFailure = { error ->
                        _state.update { it.copy(loading = false, error = error.toCoreError()) }
                    },
                )
            }
        } else {
            val category = state.selectedCategory ?: return
            val direction = state.selectedDirection ?: return
            if (hours == null || !hours.isFinite() || hours <= 0) {
                _state.update {
                    it.copy(error = CoreError.Read("INVALID_HOURS", "hours", "Enter positive hours."))
                }
                return
            }
            _state.update { it.copy(loading = true, error = null) }
            launchRead {
                val snapshot = snapshotOrNull()
                if (snapshot == null) {
                    _state.update {
                        it.copy(
                            loading = false,
                            error = CoreError.Read("STORE_UNAVAILABLE", "store", "The store cannot be read."),
                        )
                    }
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
                    editing.previewAddEntry(
                        AddEntryRequest(
                            year = year,
                            date = date,
                            category = category,
                            direction = direction,
                            hours = hours,
                            comment = state.comment,
                            status = state.defaultStatus,
                            files = snapshot.files,
                        ),
                    )
                }
                result.fold(
                    onSuccess = { editResult ->
                        _state.update {
                            it.copy(
                                step = DayEditStep.REVIEW,
                                preview = editResult.preview,
                                previewedFiles = editResult.files,
                                previewedBase = snapshot.generationId,
                                reviewId = editResult.reviewId,
                                writeTimestamp = editResult.writeTimestamp,
                                questions = editResult.questions,
                                loading = false,
                                error = null,
                            )
                        }
                    },
                    onFailure = { error ->
                        _state.update { it.copy(loading = false, error = error.toCoreError()) }
                    },
                )
            }
        }
    }

    fun onConfirm() {
        val state = _state.value
        val files = state.previewedFiles
        val year = state.year
        if (files == null || year == null || state.published) {
            return
        }
        // A pending parental question must be answered explicitly; the generic
        // confirm never publishes around it.
        if (state.questions.isNotEmpty()) {
            return
        }
        publishReviewed(state.previewedBase ?: return, files, year)
    }

    /**
     * Answer the shared additional-FMLA question with Yes: reopen a Ready
     * snapshot of the reviewed generation, replay the same request with the
     * returned review ID and timestamp, and publish only the accepted files.
     * Decline is [onBackToDraft]; any edit or store change requires a fresh
     * preview.
     */
    fun onConfirmAdditionalFmla() {
        val state = _state.value
        val reviewId = state.reviewId ?: return
        val writeTimestamp = state.writeTimestamp ?: return
        val base = state.previewedBase ?: return
        val date = state.date ?: return
        val year = state.year ?: return
        if (state.questions.isEmpty() || state.published) {
            return
        }
        _state.update { it.copy(loading = true, error = null) }
        launchRead {
            val opened = store.open()
            if (opened is OpenResult.Recoverable) {
                _state.update {
                    it.copy(
                        loading = false,
                        error = CoreError.Read(
                            "STORE_UNAVAILABLE",
                            "store",
                            "The existing data needs review before this day can be saved.",
                        ),
                    )
                }
                return@launchRead
            }
            val snapshot = (opened as? OpenResult.Ready)?.snapshot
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
                _state.update {
                    it.copy(
                        loading = false,
                        stale = true,
                        step = DayEditStep.FORM,
                        preview = null,
                        previewedFiles = null,
                        reviewId = null,
                        writeTimestamp = null,
                        questions = emptyList(),
                    )
                }
                return@launchRead
            }
            val result = runCatching {
                when (state.mode) {
                    EditMode.EDIT -> {
                        val category = state.selectedCategory ?: error("no category")
                        val direction = state.selectedDirection ?: error("no direction")
                        val hours = state.hoursText.trim().toDoubleOrNull() ?: error("no hours")
                        editing.previewEditDay(
                            EditDayRequest(
                                year = year,
                                date = date,
                                category = category,
                                direction = direction,
                                hours = hours,
                                comment = state.comment.takeIf { it.isNotBlank() },
                                files = snapshot.files,
                                reviewId = reviewId,
                                writeTimestamp = writeTimestamp,
                            ),
                        )
                    }
                    EditMode.ADD -> {
                        val category = state.selectedCategory ?: error("no category")
                        val direction = state.selectedDirection ?: error("no direction")
                        val hours = state.hoursText.trim().toDoubleOrNull() ?: error("no hours")
                        editing.previewAddEntry(
                            AddEntryRequest(
                                year = year,
                                date = date,
                                category = category,
                                direction = direction,
                                hours = hours,
                                comment = state.comment,
                                status = state.defaultStatus,
                                files = snapshot.files,
                                reviewId = reviewId,
                                writeTimestamp = writeTimestamp,
                            ),
                        )
                    }
                }
            }
            result.fold(
                onSuccess = { editResult ->
                    if (editResult.files.isEmpty() || editResult.questions.isNotEmpty()) {
                        // The accepted replay must return the stamped ledger and
                        // no pending questions; anything else is not publishable.
                        _state.update {
                            it.copy(
                                loading = false,
                                error = CoreError.Unexpected("The reviewed save did not return an accepted ledger."),
                            )
                        }
                        return@fold
                    }
                    publishReviewed(base, editResult.files, year)
                },
                onFailure = { error ->
                    _state.update {
                        it.copy(
                            loading = false,
                            error = error.toCoreError(),
                            reviewId = null,
                            writeTimestamp = null,
                            questions = emptyList(),
                        )
                    }
                },
            )
        }
    }

    private fun publishReviewed(base: String, files: Map<String, String>, year: Int) {
        _state.update { it.copy(loading = true, error = null) }
        launchRead {
            val opened = store.open()
            if (opened is OpenResult.Recoverable) {
                _state.update {
                    it.copy(
                        loading = false,
                        error = CoreError.Read(
                            "STORE_UNAVAILABLE",
                            "store",
                            "The existing data needs review before this day can be saved.",
                        ),
                    )
                }
                return@launchRead
            }
            val snapshot = opened as? OpenResult.Ready
            if (snapshot == null) {
                _state.update {
                    it.copy(
                        loading = false,
                        error = CoreError.Read("STORE_UNAVAILABLE", "store", "The store cannot be read."),
                    )
                }
                return@launchRead
            }
            val candidate = StoreCandidate()
            snapshot.snapshot.files.forEach { (name, text) -> candidate.put(name, text) }
            for ((name, text) in files) {
                candidate.put(name, text)
            }
            val published = store.publish(
                candidate,
                expectedBase = base,
                fingerprint = "day-edit:$year",
            )
            when (published) {
                is PublishResult.Published -> _state.update {
                    it.copy(loading = false, published = true, error = null, stale = false)
                }
                PublishResult.StaleBase -> _state.update {
                    it.copy(loading = false, stale = true)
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
    }

    /** The draft handed to setup so the editor can resume after creation. */
    fun draft(): EditorDraft? {
        val state = _state.value
        val date = state.date ?: return null
        return EditorDraft(
            date = date,
            mode = state.mode,
            category = state.selectedCategory ?: "",
            direction = state.selectedDirection ?: "",
            hoursText = state.hoursText,
            comment = state.comment,
        )
    }

    private fun Throwable.toCoreError(): CoreError = when (this) {
        is CoreError -> this
        else -> CoreError.Unexpected(message ?: javaClass.simpleName, this)
    }

    companion object {
        fun factory(dependencies: AppDependencies): ViewModelProvider.Factory = viewModelFactory {
            initializer {
                DayEditViewModel(
                    editing = EditingBridge(),
                    store = dependencies.store,
                )
            }
        }
    }
}
