package com.westmouthbay.useorlose.calendar

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.CoreRead
import com.westmouthbay.useorlose.core.ReportsResult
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

/** The reports list state (8B): the year selector and the summary read. */
data class ReportsUiState(
    /** Summary-screen data (I13 read; the planner's typed adapter, Q4, replaces it). */
    val result: ReportsResult? = null,
    val loading: Boolean = false,
    val error: CoreError? = null,
    /** The report-year selector (T-PREF-YEAR-01): the available years. */
    val years: List<Int> = emptyList(),
    /** The currently selected list year; the single year source for every row. */
    val selectedYear: Int? = null,
)

/**
 * 8B: the Reports tab is an eight-row list. This view model holds the year
 * selector state (the only year source, `T-PREF-YEAR-01`) and the I13
 * summary read used by the Summary screen until the typed adapter lands.
 */
class ReportsViewModel(
    private val bridge: com.westmouthbay.useorlose.core.CoreRead,
    private val store: StoreCoordinator,
    private val providedScope: CoroutineScope? = null,
) : ViewModel() {

    private val scope: CoroutineScope by lazy { providedScope ?: viewModelScope }

    private val _state = MutableStateFlow(ReportsUiState())
    val state: StateFlow<ReportsUiState> = _state.asStateFlow()

    private val trackedJobs = java.util.Collections.synchronizedList(mutableListOf<Job>())

    /** Monotonic per-load token: only the newest Summary load may publish. */
    private var summaryRequestId = 0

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

    /** List entry: set the selected year and load the available years. */
    fun begin(year: Int, localDate: LocalDate) {
        _state.update { it.copy(selectedYear = year, loading = false, error = null) }
        launchRead {
            val snapshot = (store.open() as? OpenResult.Ready)?.snapshot
            val years = snapshot?.files?.keys
                ?.filter { it.startsWith("leave_years/") && it.endsWith(".json") }
                ?.mapNotNull { it.removePrefix("leave_years/").removeSuffix(".json").toIntOrNull() }
                ?.sorted()
                ?: emptyList()
            _state.update { it.copy(years = years) }
        }
    }

    /** Switches the report year without changing any ledger data. */
    fun selectYear(year: Int) {
        if (year == _state.value.selectedYear) {
            return
        }
        _state.update { it.copy(selectedYear = year) }
    }

    /**
     * Summary screen: load the labeled Summary read for the given year.
     * The prior headline is cleared as soon as the load starts, and only
     * the newest load may publish, so a selected-year change can never
     * show another year's numbers while the matching result is still
     * arriving (CORE-001).
     */
    fun loadSummary(year: Int, localDate: LocalDate) {
        val requestId = ++summaryRequestId
        _state.update { it.copy(result = null, loading = true, error = null) }
        launchRead {
            val snapshot = (store.open() as? OpenResult.Ready)?.snapshot
            if (snapshot == null) {
                if (requestId == summaryRequestId) {
                    _state.update {
                        it.copy(
                            loading = false,
                            error = CoreError.Read("STORE_UNAVAILABLE", "store", "The store cannot be read."),
                        )
                    }
                }
                return@launchRead
            }
            val result = runCatching { bridge.reports(snapshot, year, localDate) }
            if (requestId != summaryRequestId) {
                // A newer load superseded this one: never publish its now
                // out-of-date headline.
                return@launchRead
            }
            result.fold(
                onSuccess = { reports ->
                    if (reports.year != year) {
                        // A response for another year is not a matching
                        // result: keep the cleared headline.
                        _state.update { it.copy(loading = false, error = null) }
                        return@launchRead
                    }
                    _state.update { it.copy(result = reports, loading = false, error = null) }
                },
                onFailure = { error ->
                    _state.update { it.copy(result = null, loading = false, error = error.toCoreError()) }
                },
            )
        }
    }

    private fun Throwable.toCoreError(): CoreError = when (this) {
        is CoreError -> this
        else -> CoreError.Unexpected(message ?: javaClass.simpleName, this)
    }

    companion object {
        fun factory(dependencies: AppDependencies): ViewModelProvider.Factory = viewModelFactory {
            initializer {
                ReportsViewModel(
                    bridge = dependencies.bridge,
                    store = dependencies.store,
                )
            }
        }
    }
}
