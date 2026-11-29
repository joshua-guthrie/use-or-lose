package com.westmouthbay.useorlose.calendar

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CarryoverStatusResult
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.MaintenanceBridge
import com.westmouthbay.useorlose.core.MaintenanceRead
import com.westmouthbay.useorlose.core.MaintenanceResult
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

/** The maintenance operations the app exposes. */
enum class MaintenanceKind {
    CARRYOVER_STATUS,
    RECONCILE,
    FORCE_BALANCE,
    ACCRUAL_CHANGE,
    STARTING_BALANCE,
}

data class MaintenanceUiState(
    val kind: MaintenanceKind = MaintenanceKind.CARRYOVER_STATUS,
    val year: Int? = null,
    val status: CarryoverStatusResult? = null,
    val reviewFingerprint: String? = null,
    val reviewOpenings: Map<Int, Map<String, Double>> = emptyMap(),
    val date: String = "",
    val category: String = "",
    val hours: String = "",
    val reason: String = "",
    val preview: MaintenanceResult? = null,
    val loading: Boolean = false,
    val error: CoreError? = null,
    val published: Boolean = false,
    val stale: Boolean = false,
)

/**
 * The maintenance flows: the 02-02 carryover warning, the reconciliation
 * review, force balance, accrual changes and starting-balance corrections.
 * Every mutation recomputes through the shared core and publishes once.
 */
class MaintenanceViewModel(
    private val maintenance: MaintenanceRead,
    private val store: StoreCoordinator,
    private val providedScope: CoroutineScope? = null,
) : ViewModel() {

    private val scope: CoroutineScope by lazy { providedScope ?: viewModelScope }

    private val _state = MutableStateFlow(MaintenanceUiState())
    val state: StateFlow<MaintenanceUiState> = _state.asStateFlow()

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

    private suspend fun storeFiles(snapshot: StorageSnapshot): StoreFiles =
        StoreFiles(snapshot.files)

    fun checkStatus(year: Int) {
        _state.update { it.copy(kind = MaintenanceKind.CARRYOVER_STATUS, year = year, loading = true, error = null) }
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
                maintenance.carryoverStatus(year, storeFiles(snapshot), snapshot.files["config.json"])
            }
            result.fold(
                onSuccess = { status ->
                    _state.update { it.copy(status = status, loading = false, error = null) }
                },
                onFailure = { error ->
                    _state.update { it.copy(status = null, loading = false, error = error.toCoreError()) }
                },
            )
        }
    }

    fun acknowledge(year: Int) {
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
                maintenance.acknowledgeCarryover(year, storeFiles(snapshot), snapshot.files["config.json"])
            }
            result.fold(
                onSuccess = { maintenanceResult ->
                    publish(snapshot, maintenanceResult, "acknowledge:$year")
                },
                onFailure = { error ->
                    _state.update { it.copy(loading = false, error = error.toCoreError()) }
                },
            )
        }
    }

    fun previewReconcile(year: Int) {
        _state.update { it.copy(kind = MaintenanceKind.RECONCILE, year = year, loading = true, error = null) }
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
                maintenance.reconcilePreview(year, storeFiles(snapshot), snapshot.files["config.json"])
            }
            result.fold(
                onSuccess = { preview ->
                    _state.update {
                        it.copy(
                            reviewFingerprint = preview.previewFingerprint,
                            reviewOpenings = preview.openingsByYear,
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

    fun applyReconcile(year: Int) {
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
                val preview = maintenance.reconcilePreview(year, storeFiles(snapshot), snapshot.files["config.json"])
                if (preview.previewFingerprint != _state.value.reviewFingerprint) {
                    throw CoreError.Read("STALE_PREVIEW", "request", "The store changed; review again.")
                }
                MaintenanceResult(files = preview.files, preview = org.json.JSONObject())
            }
            result.fold(
                onSuccess = { maintenanceResult ->
                    publish(snapshot, maintenanceResult, "reconcile:$year")
                },
                onFailure = { error ->
                    _state.update { it.copy(loading = false, error = error.toCoreError()) }
                },
            )
        }
    }

    private suspend fun publish(snapshot: StorageSnapshot, result: MaintenanceResult, fingerprint: String) {
        val candidate = StoreCandidate()
        snapshot.files.forEach { (name, text) -> candidate.put(name, text) }
        for ((name, text) in result.files) {
            candidate.put(name, text)
        }
        val published = store.publish(candidate, expectedBase = snapshot.generationId, fingerprint = fingerprint)
        when (published) {
            is PublishResult.Published -> _state.update {
                it.copy(loading = false, published = true, error = null, stale = false)
            }
            PublishResult.StaleBase -> _state.update { it.copy(loading = false, stale = true) }
            is PublishResult.Rejected -> _state.update {
                it.copy(
                    loading = false,
                    error = CoreError.Read("REJECTED", "store", published.issues.joinToString("; ") { it.message }),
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

    fun beginForceBalance(year: Int) = _state.update {
        it.copy(kind = MaintenanceKind.FORCE_BALANCE, year = year, date = "", category = "", hours = "", reason = "", error = null, published = false)
    }

    fun beginAccrualChange(year: Int) = _state.update {
        it.copy(kind = MaintenanceKind.ACCRUAL_CHANGE, year = year, date = "", category = "", hours = "", reason = "", error = null, published = false)
    }

    fun beginStartingBalance(year: Int) = _state.update {
        it.copy(kind = MaintenanceKind.STARTING_BALANCE, year = year, category = "", hours = "", reason = "", error = null, published = false)
    }

    fun onDateChanged(value: String) = _state.update { it.copy(date = value) }

    fun onCategoryChanged(value: String) = _state.update { it.copy(category = value) }

    fun onHoursChanged(value: String) = _state.update { it.copy(hours = value) }

    fun onReasonChanged(value: String) = _state.update { it.copy(reason = value) }

    fun submit() {
        val state = _state.value
        val year = state.year ?: return
        val hours = state.hours.trim().toDoubleOrNull()
        if (hours == null || !hours.isFinite() || hours < 0) {
            _state.update { it.copy(error = CoreError.Read("INVALID_HOURS", "hours", "Enter valid nonnegative hours.")) }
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
            val files = storeFiles(snapshot)
            val result = runCatching {
                when (state.kind) {
                    MaintenanceKind.FORCE_BALANCE -> {
                        val date = runCatching { LocalDate.parse(state.date) }.getOrNull()
                        if (date == null) {
                            throw CoreError.Read("INVALID_REQUEST", "date", "Enter the date as YYYY-MM-DD.")
                        }
                        maintenance.forceBalance(year, date, state.category, hours, state.reason, files)
                    }
                    MaintenanceKind.ACCRUAL_CHANGE -> {
                        val date = runCatching { LocalDate.parse(state.date) }.getOrNull()
                        if (date == null) {
                            throw CoreError.Read("INVALID_REQUEST", "date", "Enter the effective date as YYYY-MM-DD.")
                        }
                        maintenance.accrualChange(year, state.category, date, hours, state.reason, files)
                    }
                    MaintenanceKind.STARTING_BALANCE ->
                        maintenance.startingBalance(year, state.category, hours, state.reason, files)
                    else -> null
                }
            }
            result.fold(
                onSuccess = { maintenanceResult ->
                    if (maintenanceResult == null) {
                        _state.update {
                            it.copy(
                                loading = false,
                                error = CoreError.Read("INVALID_REQUEST", "request", "Choose a maintenance action."),
                            )
                        }
                        return@fold
                    }
                    publish(snapshot, maintenanceResult, "maintenance:${state.kind}:$year")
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
                MaintenanceViewModel(
                    maintenance = MaintenanceBridge(),
                    store = dependencies.store,
                )
            }
        }
    }
}
