package com.westmouthbay.useorlose.calendar

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.MaintenanceBridge
import com.westmouthbay.useorlose.core.MaintenanceRead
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
import org.json.JSONArray

/** The legacy-opening repair state (I18 T-DATA-REPAIR-01). */
data class RepairUiState(
    val changes: List<String> = emptyList(),
    val loading: Boolean = false,
    val error: CoreError? = null,
    val applied: Boolean = false,
)

/**
 * The legacy-opening repair (T-DATA-REPAIR-01): previews the shared
 * normalization (removed legacy audit history and voided rows), then
 * applies only the reviewed representation. Idempotent.
 */
class RepairViewModel(
    private val maintenance: MaintenanceRead,
    private val store: StoreCoordinator,
    private val providedScope: CoroutineScope? = null,
) : ViewModel() {

    private val scope: CoroutineScope by lazy { providedScope ?: viewModelScope }

    private val _state = MutableStateFlow(RepairUiState())
    val state: StateFlow<RepairUiState> = _state.asStateFlow()

    private val trackedJobs = java.util.Collections.synchronizedList(mutableListOf<Job>())

    private fun launchWork(block: suspend () -> Unit) {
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

    fun preview() {
        _state.update { it.copy(loading = true, error = null, applied = false) }
        launchWork {
            val snapshot = (store.open() as? OpenResult.Ready)?.snapshot
            if (snapshot == null) {
                _state.update {
                    it.copy(loading = false, error = CoreError.Read("STORE_UNAVAILABLE", "store", "The store cannot be read."))
                }
                return@launchWork
            }
            val outcome = runCatching { maintenance.repairPreview(snapshot) }
            _state.update {
                it.copy(
                    loading = false,
                    changes = outcome.getOrNull()?.preview?.optJSONArray("changes")?.let { array ->
                        (0 until array.length()).map { index -> array.getJSONObject(index).getString("file") }
                    } ?: emptyList(),
                    error = outcome.exceptionOrNull()?.let { throwable ->
                        if (throwable is CoreError) throwable else CoreError.Unexpected(throwable.message ?: "repair", throwable)
                    },
                )
            }
        }
    }

    fun apply() {
        _state.update { it.copy(loading = true, error = null) }
        launchWork {
            val snapshot = (store.open() as? OpenResult.Ready)?.snapshot
            if (snapshot == null) {
                _state.update {
                    it.copy(loading = false, error = CoreError.Read("STORE_UNAVAILABLE", "store", "The store cannot be read."))
                }
                return@launchWork
            }
            val outcome = runCatching {
                val result = maintenance.repairApply(snapshot)
                if (result.files.isEmpty()) {
                    _state.update { it.copy(loading = false, applied = true, changes = emptyList()) }
                    return@launchWork
                }
                val candidate = StoreCandidate(snapshot.files)
                for ((name, text) in result.files) {
                    candidate.put(name, text)
                }
                when (store.publish(candidate, expectedBase = snapshot.generationId, fingerprint = "repair:legacy")) {
                    is PublishResult.Published -> _state.update {
                        it.copy(loading = false, applied = true, changes = emptyList())
                    }
                    else -> _state.update {
                        it.copy(loading = false, error = CoreError.Read("REPAIR_FAILED", "store", "The repair could not be written."))
                    }
                }
            }
            if (outcome.isFailure) {
                _state.update {
                    it.copy(
                        loading = false,
                        error = outcome.exceptionOrNull()?.let { throwable ->
                            if (throwable is CoreError) throwable else CoreError.Unexpected(throwable.message ?: "repair", throwable)
                        },
                    )
                }
            }
        }
    }

    companion object {
        fun factory(dependencies: AppDependencies): ViewModelProvider.Factory = viewModelFactory {
            initializer {
                RepairViewModel(
                    maintenance = MaintenanceBridge(),
                    store = dependencies.store,
                )
            }
        }
    }
}
