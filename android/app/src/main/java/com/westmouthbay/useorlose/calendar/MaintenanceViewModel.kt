package com.westmouthbay.useorlose.calendar

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CarryoverStatusResult
import com.westmouthbay.useorlose.core.CoreRead
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.MaintenanceBridge
import com.westmouthbay.useorlose.core.MaintenanceRead
import com.westmouthbay.useorlose.core.MaintenanceResult
import com.westmouthbay.useorlose.core.ReconcilePreview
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

data class ReconcileReview(val generationId: String, val plan: ReconcilePreview)

data class MaintenanceUiState(
    val kind: MaintenanceKind = MaintenanceKind.CARRYOVER_STATUS,
    val year: Int? = null,
    val status: CarryoverStatusResult? = null,
    val reconcileReview: ReconcileReview? = null,
    val date: String = "",
    val category: String = "",
    val hours: String = "",
    val reason: String = "",
    val preview: MaintenanceResult? = null,
    val previewedBase: String? = null,
    val currentBalance: Double = 0.0,
    val currentBalanceLoaded: Boolean = false,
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
    private val bridge: CoreRead,
    private val store: StoreCoordinator,
    private val providedScope: CoroutineScope? = null,
) : ViewModel() {

    private val scope: CoroutineScope by lazy { providedScope ?: viewModelScope }

    private val _state = MutableStateFlow(MaintenanceUiState())
    val state: StateFlow<MaintenanceUiState> = _state.asStateFlow()

    private val trackedJobs = java.util.Collections.synchronizedList(mutableListOf<Job>())
    private var formRequestId = 0

    private fun launchRead(block: suspend () -> Unit) {
        val job = scope.launch { block() }
        trackedJobs += job
        job.invokeOnCompletion { trackedJobs.remove(job) }
    }

    /** Test-only: wait for launched work to finish. */
    suspend fun awaitIdle() {
        while (true) {
            val pending = synchronized(trackedJobs) { trackedJobs.toList() }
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
                    publish(snapshot, maintenanceResult.files, "acknowledge:$year")
                },
                onFailure = { error ->
                    _state.update { it.copy(loading = false, error = error.toCoreError()) }
                },
            )
        }
    }

    fun previewReconcile(year: Int) = loadReconcileReview(year, stale = false)

    private fun loadReconcileReview(year: Int, stale: Boolean) {
        val requestId = ++formRequestId
        _state.value = MaintenanceUiState(kind = MaintenanceKind.RECONCILE, year = year, loading = true, stale = stale)
        launchRead {
            val snapshot = snapshotOrNull()
            if (requestId != formRequestId) return@launchRead
            if (snapshot == null) {
                failReconcile(CoreError.Read("STORE_UNAVAILABLE", "store", "The store cannot be read."))
                return@launchRead
            }
            val result = runCatching { maintenance.reconcilePreview(year, storeFiles(snapshot)) }
            if (requestId != formRequestId) return@launchRead
            result.fold(
                onSuccess = { plan -> showReconcileReview(snapshot, plan, stale) },
                onFailure = { error -> failReconcile(error.toCoreError()) },
            )
        }
    }

    fun cancelReconcile() = changeForm { MaintenanceUiState() }

    fun applyReconcile() {
        val state = _state.value
        val year = state.year ?: return
        val review = state.reconcileReview ?: return
        if (state.kind != MaintenanceKind.RECONCILE || state.loading || state.published ||
            review.plan.affectedYears.isEmpty()
        ) return

        val requestId = ++formRequestId
        _state.update { it.copy(loading = true, error = null) }
        launchRead {
            val snapshot = snapshotOrNull()
            if (requestId != formRequestId) return@launchRead
            if (snapshot == null) {
                failReconcile(CoreError.Read("STORE_UNAVAILABLE", "store", "The store cannot be read."))
                return@launchRead
            }
            if (snapshot.generationId != review.generationId) {
                loadReconcileReview(year, stale = true)
                return@launchRead
            }
            val result = runCatching { maintenance.reconcilePreview(year, storeFiles(snapshot)) }
            if (requestId != formRequestId) return@launchRead
            result.fold(
                onSuccess = { plan ->
                    if (plan.previewFingerprint != review.plan.previewFingerprint) {
                        showReconcileReview(snapshot, plan, stale = true)
                    } else {
                        publish(snapshot, review.plan.files, plan.previewFingerprint, requestId) {
                            loadReconcileReview(year, stale = true)
                        }
                    }
                },
                onFailure = { error -> failReconcile(error.toCoreError()) },
            )
        }
    }

    private fun showReconcileReview(snapshot: StorageSnapshot, plan: ReconcilePreview, stale: Boolean) {
        _state.update {
            it.copy(reconcileReview = ReconcileReview(snapshot.generationId, plan), loading = false, stale = stale)
        }
    }

    private fun failReconcile(error: CoreError) {
        _state.update { it.copy(reconcileReview = null, loading = false, error = error) }
    }

    private suspend fun publish(
        snapshot: StorageSnapshot,
        files: Map<String, String>,
        fingerprint: String,
        requestId: Int? = null,
        onStale: (() -> Unit)? = null,
    ) {
        val candidate = StoreCandidate(snapshot.files)
        for ((name, text) in files) {
            candidate.put(name, text)
        }
        val published = store.publish(candidate, expectedBase = snapshot.generationId, fingerprint = fingerprint)
        if (requestId != null && requestId != formRequestId) return
        when (published) {
            is PublishResult.Published -> _state.update {
                it.copy(loading = false, published = true, error = null, stale = false)
            }
            PublishResult.StaleBase -> onStale?.invoke() ?: _state.update { it.copy(loading = false, stale = true) }
            is PublishResult.Rejected -> _state.update {
                val code = if (published.issues.any { issue -> issue.code == "RECOVERY_REQUIRED" }) {
                    "RECOVERY_REQUIRED"
                } else {
                    "REJECTED"
                }
                it.copy(
                    loading = false,
                    reconcileReview = it.reconcileReview.takeUnless { code == "RECOVERY_REQUIRED" },
                    error = CoreError.Read(code, "store", published.issues.joinToString("; ") { it.message }),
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

    fun beginForceBalance(year: Int) = changeForm { MaintenanceUiState(kind = MaintenanceKind.FORCE_BALANCE, year = year) }

    fun beginAccrualChange(year: Int) = changeForm { MaintenanceUiState(kind = MaintenanceKind.ACCRUAL_CHANGE, year = year) }

    fun beginStartingBalance(year: Int) = changeForm { MaintenanceUiState(kind = MaintenanceKind.STARTING_BALANCE, year = year) }

    fun onDateChanged(value: String) = changeForm { it.copy(date = value) }

    fun onCategoryChanged(value: String) {
        changeForm { it.copy(category = value, currentBalanceLoaded = false) }
        refreshCurrentBalance()
    }

    fun onHoursChanged(value: String) = changeForm { it.copy(hours = value) }

    fun onReasonChanged(value: String) = changeForm { it.copy(reason = value) }

    private fun changeForm(change: (MaintenanceUiState) -> MaintenanceUiState) {
        formRequestId++
        _state.update { change(it).copy(loading = false, preview = null, previewedBase = null) }
    }

    fun submit() {
        val state = _state.value
        val year = state.year ?: return
        if (state.loading || state.published) return
        val hours = state.hours.trim().toDoubleOrNull()
        if (hours == null || !hours.isFinite() || hours < 0) {
            _state.update { it.copy(error = CoreError.Read("INVALID_HOURS", "hours", "Enter valid nonnegative hours.")) }
            return
        }
        if (state.reason.isBlank()) {
            _state.update { it.copy(error = CoreError.Read("INVALID_REQUEST", "reason", "A reason is required.")) }
            return
        }
        val requestId = ++formRequestId
        _state.update { it.copy(loading = true, error = null) }
        launchRead {
            val snapshot = snapshotOrNull()
            if (requestId != formRequestId) return@launchRead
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
            if (requestId != formRequestId) return@launchRead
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
                    if (state.kind == MaintenanceKind.FORCE_BALANCE) {
                        // The board's two-step flow: review the adjustment
                        // before applying.
                        _state.update {
                            it.copy(
                                preview = maintenanceResult,
                                previewedBase = snapshot.generationId,
                                loading = false,
                                error = null,
                            )
                        }
                    } else {
                        publish(snapshot, maintenanceResult.files, "maintenance:${state.kind}:$year", requestId)
                    }
                },
                onFailure = { error ->
                    _state.update { it.copy(loading = false, error = error.toCoreError()) }
                },
            )
        }
    }

    /** Apply a reviewed force-balance adjustment. */
    fun applyReviewed() {
        val state = _state.value
        val preview = state.preview ?: return
        val base = state.previewedBase ?: return
        val year = state.year ?: return
        if (state.kind != MaintenanceKind.FORCE_BALANCE || state.loading || state.published) return
        val requestId = ++formRequestId
        _state.update { it.copy(loading = true, error = null) }
        launchRead {
            val snapshot = snapshotOrNull()
            if (requestId != formRequestId) return@launchRead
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
                refreshForceBalanceReview()
                return@launchRead
            }
            publish(snapshot, preview.files, "maintenance:${state.kind}:$year", requestId, ::refreshForceBalanceReview)
        }
    }

    private fun refreshForceBalanceReview() {
        _state.update { it.copy(loading = false, preview = null, previewedBase = null, stale = true) }
        submit()
    }

    /** Back from the review to the form, preserving the draft. */
    fun backToForm() = changeForm { it.copy(error = null, stale = false) }

    /** Load the current balance for the chosen category and date. */
    fun refreshCurrentBalance() {
        val state = _state.value
        val year = state.year ?: return
        val date = runCatching { LocalDate.parse(state.date) }.getOrNull() ?: return
        launchRead {
            val snapshot = snapshotOrNull() ?: return@launchRead
            val result = runCatching {
                bridge.datedBalance(
                    snapshot,
                    com.westmouthbay.useorlose.core.DatedBalanceRequest(asOf = date, year = year),
                    date,
                )
            }
            result.fold(
                onSuccess = { balance ->
                    _state.update {
                        it.copy(
                            currentBalance = balance.balances[state.category] ?: 0.0,
                            currentBalanceLoaded = true,
                        )
                    }
                },
                onFailure = { _state.update { it.copy(currentBalanceLoaded = false) } },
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
                    bridge = dependencies.bridge,
                    store = dependencies.store,
                )
            }
        }
    }
}
