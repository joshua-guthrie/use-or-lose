package com.westmouthbay.useorlose.calendar

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.ParentalResult
import com.westmouthbay.useorlose.core.TimeSource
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

/** The parental-details state (I12). */
data class ParentalUiState(
    val result: ParentalResult? = null,
    val loading: Boolean = false,
    val error: CoreError? = null,
)

/**
 * The read-only parental details: the active PPL windows and the FMLA
 * summary from the shared core.
 */
class ParentalViewModel(
    private val bridge: com.westmouthbay.useorlose.core.CoreRead,
    private val store: StoreCoordinator,
    private val timeSource: TimeSource,
    private val providedScope: CoroutineScope? = null,
) : ViewModel() {

    private val scope: CoroutineScope by lazy { providedScope ?: viewModelScope }

    private val _state = MutableStateFlow(ParentalUiState())
    val state: StateFlow<ParentalUiState> = _state.asStateFlow()

    private val trackedJobs = java.util.Collections.synchronizedList(mutableListOf<Job>())

    /** Monotonic per-selection token: only the newest begin may publish. */
    private var beginRequestId = 0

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

    fun begin(year: Int, asOf: LocalDate) {
        val requestId = ++beginRequestId
        // The injected device day is captured once per selection and drives
        // confirmed-versus-planned status; asOf only chooses the cutoff.
        val today = timeSource.today()
        _state.update { it.copy(result = null, loading = true, error = null) }
        launchRead {
            val snapshot = (store.open() as? OpenResult.Ready)?.snapshot
            if (snapshot == null) {
                if (requestId == beginRequestId) {
                    _state.update {
                        it.copy(
                            loading = false,
                            error = CoreError.Read("STORE_UNAVAILABLE", "store", "The store cannot be read."),
                        )
                    }
                }
                return@launchRead
            }
            val result = runCatching { bridge.parental(snapshot, year, asOf, today) }
            if (requestId != beginRequestId) {
                // A newer selection superseded this load: never publish its
                // now out-of-date result.
                return@launchRead
            }
            result.fold(
                onSuccess = { parental ->
                    _state.update { it.copy(result = parental, loading = false, error = null) }
                },
                onFailure = { error ->
                    // Typed failures clear any old result and show Unavailable.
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
                ParentalViewModel(
                    bridge = dependencies.bridge,
                    store = dependencies.store,
                    timeSource = dependencies.timeSource,
                )
            }
        }
    }
}
