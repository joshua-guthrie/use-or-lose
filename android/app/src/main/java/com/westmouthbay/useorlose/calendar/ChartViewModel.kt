package com.westmouthbay.useorlose.calendar

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.BalanceSeriesResult
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.CumulativeUsageResult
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

/** The chart state (I14). */
data class ChartUiState(
    val balance: BalanceSeriesResult? = null,
    val cumulative: CumulativeUsageResult? = null,
    val loading: Boolean = false,
    val error: CoreError? = null,
)

/**
 * The time-series charts: the balance-over-time series and the cumulative
 * usage, both from the shared facade.
 */
class ChartViewModel(
    private val bridge: com.westmouthbay.useorlose.core.CoreRead,
    private val store: StoreCoordinator,
    private val providedScope: CoroutineScope? = null,
) : ViewModel() {

    private val scope: CoroutineScope by lazy { providedScope ?: viewModelScope }

    private val _state = MutableStateFlow(ChartUiState())
    val state: StateFlow<ChartUiState> = _state.asStateFlow()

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

    fun begin(year: Int, category: String, localDate: LocalDate) {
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
            val balance = runCatching { bridge.balanceSeries(snapshot, year, category, localDate) }
            val cumulative = runCatching { bridge.cumulativeUsage(snapshot, year, listOf(category), localDate) }
            _state.update {
                it.copy(
                    balance = balance.getOrNull(),
                    cumulative = cumulative.getOrNull(),
                    loading = false,
                    error = balance.exceptionOrNull()?.toCoreError() ?: cumulative.exceptionOrNull()?.toCoreError(),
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
                ChartViewModel(
                    bridge = dependencies.bridge,
                    store = dependencies.store,
                )
            }
        }
    }
}
