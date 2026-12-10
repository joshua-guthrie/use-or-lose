package com.westmouthbay.useorlose.calendar

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.TimeSource
import com.westmouthbay.useorlose.core.YearOverYearResult
import com.westmouthbay.useorlose.storage.OpenResult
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
 * The seven approved comparison categories for the year-over-year screen
 * (T-REP-YOY-01), the same set as the shared renderer's
 * `COMPARISON_CATEGORY_LABELS` order in `report_labels.py`: annual, sick,
 * overtime, credit, comp, travel comp, and time-off award. `religious_comp`
 * and `restored_annual` are no longer offered here.
 */
internal val YOY_COMPARISON_CATEGORIES = listOf(
    "annual",
    "sick",
    "overtime",
    "credit",
    "comp",
    "travel_comp",
    "time_off_award",
)

/** The year-over-year comparison state (I15). */
data class YearOverYearUiState(
    val result: YearOverYearResult? = null,
    val loading: Boolean = false,
    val error: CoreError? = null,
)

/**
 * The year-over-year comparison (T-REP-YOY-01): one day of year across all
 * stored leave years. The same month/day clamps to each year's calendar
 * (Feb 29 becomes Feb 28 in common years). The screen's default comparison
 * day is always the injected clock's today (issue #57); selector changes
 * honor the picked month, day and category.
 */
class YearOverYearViewModel(
    private val bridge: com.westmouthbay.useorlose.core.CoreRead,
    private val store: StoreCoordinator,
    private val timeSource: TimeSource,
    private val providedScope: CoroutineScope? = null,
) : ViewModel() {

    private val scope: CoroutineScope by lazy { providedScope ?: viewModelScope }

    private val _state = MutableStateFlow(YearOverYearUiState())
    val state: StateFlow<YearOverYearUiState> = _state.asStateFlow()

    private val trackedJobs = java.util.Collections.synchronizedList(mutableListOf<Job>())

    private fun launchWork(block: suspend () -> Unit) {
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

    /**
     * The navigation host's entry call. The screen's default comparison day
     * is always the injected clock's today (issue #57), so the entry
     * selection is re-derived from [TimeSource] and the month/day values the
     * host still passes (the old Feb 29 defaults) are ignored. Selector
     * changes go through [select].
     */
    fun load(month: Int, day: Int, category: String, localDate: LocalDate) {
        val today = timeSource.today()
        loadInternal(today.monthValue, today.dayOfMonth, category, localDate)
    }

    /** A selector change: honor the picked month, day and category. */
    fun select(month: Int, day: Int, category: String, localDate: LocalDate) {
        loadInternal(month, day, category, localDate)
    }

    /** The injected clock's today, the screen's default selector values. */
    fun today(): LocalDate = timeSource.today()

    private fun loadInternal(month: Int, day: Int, category: String, localDate: LocalDate) {
        _state.update { it.copy(loading = true, error = null) }
        launchWork {
            val snapshot = (store.open() as? OpenResult.Ready)?.snapshot
            if (snapshot == null) {
                _state.update {
                    it.copy(
                        loading = false,
                        error = CoreError.Read("STORE_UNAVAILABLE", "store", "The store cannot be read."),
                    )
                }
                return@launchWork
            }
            val result = runCatching { bridge.yearOverYear(snapshot, month, day, category, localDate) }
            _state.update {
                it.copy(
                    result = result.getOrNull(),
                    loading = false,
                    error = result.exceptionOrNull()?.let { throwable ->
                        if (throwable is CoreError) throwable else CoreError.Unexpected(throwable.message ?: "yoy", throwable)
                    },
                )
            }
        }
    }

    companion object {
        fun factory(dependencies: AppDependencies): ViewModelProvider.Factory = viewModelFactory {
            initializer {
                YearOverYearViewModel(
                    bridge = dependencies.bridge,
                    store = dependencies.store,
                    timeSource = dependencies.timeSource,
                )
            }
        }
    }
}
