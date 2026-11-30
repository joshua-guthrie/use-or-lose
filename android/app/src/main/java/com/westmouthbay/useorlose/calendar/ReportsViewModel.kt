package com.westmouthbay.useorlose.calendar

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreError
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

/** The reports state (I13). */
data class ReportsUiState(
    val result: ReportsResult? = null,
    val loading: Boolean = false,
    val error: CoreError? = null,
    /** The report-year selector (T-PREF-YEAR-01): the available years. */
    val years: List<Int> = emptyList(),
)

/**
 * The read-only reports: the year summary, the monthly series and the
 * heatmap inputs from the shared reports read.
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

    fun begin(year: Int, localDate: LocalDate) {
        _state.update { it.copy(loading = true, error = null) }
        launchRead {
            val snapshot = (store.open() as? OpenResult.Ready)?.snapshot
            val years = snapshot?.files?.keys
                ?.filter { it.startsWith("leave_years/") && it.endsWith(".json") }
                ?.mapNotNull { it.removePrefix("leave_years/").removeSuffix(".json").toIntOrNull() }
                ?.sorted()
                ?: emptyList()
            _state.update { it.copy(years = years) }
        }
        load(year, localDate)
    }

    /** Switches the report year without changing any ledger data. */
    fun selectYear(year: Int, localDate: LocalDate) {
        if (year == _state.value.result?.year) {
            return
        }
        load(year, localDate)
    }

    private fun load(year: Int, localDate: LocalDate) {
        _state.update { it.copy(loading = true, error = null) }
        launchRead {
            val snapshot = (store.open() as? OpenResult.Ready)?.snapshot
            if (snapshot == null) {
                _state.update {
                    it.copy(
                        loading = false,
                        error = CoreError.Read("STORE_UNAVAILABLE", "store", "The store cannot be read."),
                    )
                }
                return@launchRead
            }
            val result = runCatching { bridge.reports(snapshot, year, localDate) }
            result.fold(
                onSuccess = { reports ->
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
