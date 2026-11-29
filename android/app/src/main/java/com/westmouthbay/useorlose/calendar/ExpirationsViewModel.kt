package com.westmouthbay.useorlose.calendar

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.ExpiringLot
import com.westmouthbay.useorlose.core.MaintenanceBridge
import com.westmouthbay.useorlose.core.MaintenanceRead
import com.westmouthbay.useorlose.core.StoreFiles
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

/**
 * The expiring-leave list and the extension review (I11): the read-only
 * lots from the shared facade and one reviewed extension published through
 * the store. The internal lot id is never rendered.
 */
class ExpirationsViewModel(
    private val bridge: com.westmouthbay.useorlose.core.CoreRead,
    private val maintenance: MaintenanceRead,
    private val store: StoreCoordinator,
    private val providedScope: CoroutineScope? = null,
) : ViewModel() {

    private val scope: CoroutineScope by lazy { providedScope ?: viewModelScope }

    private val _state = MutableStateFlow(ExpirationsUiState())
    val state: StateFlow<ExpirationsUiState> = _state.asStateFlow()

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

    private suspend fun snapshotOrNull(): StorageSnapshot? =
        (store.open() as? OpenResult.Ready)?.snapshot

    fun begin(year: Int, asOf: LocalDate) {
        _state.update {
            ExpirationsUiState(year = year)
        }
        load(year, asOf)
    }

    private fun load(year: Int, asOf: LocalDate) {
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
            val result = runCatching { bridge.expirations(snapshot, year, asOf, asOf) }
            result.fold(
                onSuccess = { expirations ->
                    _state.update {
                        it.copy(rows = expirations.rows, loading = false, error = null, selected = null)
                    }
                },
                onFailure = { error ->
                    _state.update { it.copy(loading = false, error = error.toCoreError()) }
                },
            )
        }
    }

    fun onSelect(lot: ExpiringLot) = _state.update {
        it.copy(selected = lot, newDate = "", reason = "", error = null, stale = false)
    }

    fun onBack() = _state.update { it.copy(selected = null, error = null, stale = false) }

    fun onNewDateChanged(value: String) = _state.update { it.copy(newDate = value) }

    fun onReasonChanged(value: String) = _state.update { it.copy(reason = value) }

    fun submit() {
        val state = _state.value
        val lot = state.selected ?: return
        val year = lot.year
        val newDate = runCatching { LocalDate.parse(state.newDate) }.getOrNull()
        if (newDate == null) {
            _state.update { it.copy(error = CoreError.Read("INVALID_REQUEST", "date", "Enter the new date as YYYY-MM-DD.")) }
            return
        }
        if (state.reason.isBlank()) {
            _state.update { it.copy(error = CoreError.Read("INVALID_REQUEST", "reason", "A reason is required.")) }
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
            val result = runCatching {
                maintenance.expirationExtend(
                    year = year,
                    transactionId = lot.id,
                    newDate = newDate,
                    reason = state.reason,
                    store = StoreFiles(snapshot.files),
                    configJson = snapshot.files["config.json"],
                )
            }
            result.fold(
                onSuccess = { maintenanceResult ->
                    val candidate = StoreCandidate()
                    snapshot.files.forEach { (name, text) -> candidate.put(name, text) }
                    for ((name, text) in maintenanceResult.files) {
                        candidate.put(name, text)
                    }
                    val publishOutcome = store.publish(
                        candidate,
                        expectedBase = snapshot.generationId,
                        fingerprint = "extend:${lot.id}",
                    )
                    when (publishOutcome) {
                        is PublishResult.Published -> _state.update {
                            it.copy(loading = false, published = true, error = null, stale = false)
                        }
                        PublishResult.StaleBase -> _state.update { it.copy(loading = false, stale = true) }
                        is PublishResult.Rejected -> _state.update {
                            it.copy(
                                loading = false,
                                error = CoreError.Read(
                                    "REJECTED",
                                    "store",
                                    publishOutcome.issues.joinToString("; ") { it.message },
                                ),
                            )
                        }
                        is PublishResult.Failed -> _state.update {
                            it.copy(
                                loading = false,
                                error = CoreError.Unexpected("Store publish failed: ${publishOutcome.reason}"),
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

    private fun Throwable.toCoreError(): CoreError = when (this) {
        is CoreError -> this
        else -> CoreError.Unexpected(message ?: javaClass.simpleName, this)
    }

    companion object {
        fun factory(dependencies: AppDependencies): ViewModelProvider.Factory = viewModelFactory {
            initializer {
                ExpirationsViewModel(
                    bridge = dependencies.bridge,
                    maintenance = MaintenanceBridge(),
                    store = dependencies.store,
                )
            }
        }
    }
}
