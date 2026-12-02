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
import com.westmouthbay.useorlose.core.RestoreSummary
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StorageSnapshot
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class RestoreReview(val generationId: String?, val summary: RestoreSummary)

data class RestoreCompletion(val snapshot: StorageSnapshot, val changedFiles: Int)

data class RestoreUiState(
    val archiveName: String? = null,
    val mode: String = "merge",
    val review: RestoreReview? = null,
    val loading: Boolean = false,
    val stale: Boolean = false,
    val error: CoreError? = null,
    val completion: RestoreCompletion? = null,
)

/** Reviews an exact archive selection and publishes against the reviewed generation. */
class RestoreViewModel(
    private val maintenance: MaintenanceRead,
    private val store: StoreCoordinator,
    private val providedScope: CoroutineScope? = null,
) : ViewModel() {

    private val scope: CoroutineScope by lazy { providedScope ?: viewModelScope }
    private val _state = MutableStateFlow(RestoreUiState())
    val state: StateFlow<RestoreUiState> = _state.asStateFlow()
    private var selected: RestoreArchive? = null
    private var requestId = 0
    private var work: Job? = null

    private fun launchWork(operation: suspend (Int) -> Unit) {
        val id = ++requestId
        work?.cancel()
        val job = scope.launch(start = CoroutineStart.LAZY) {
            try {
                operation(id)
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                if (id == requestId) {
                    fail(if (error is CoreError) error else CoreError.Unexpected("Restore could not be completed.", error))
                }
            }
        }
        work = job
        job.start()
    }

    /** Test-only: wait for the current request and any refreshed review it starts. */
    suspend fun awaitIdle() {
        while (true) {
            val current = work ?: return
            current.join()
            if (current === work) return
        }
    }

    fun select(read: suspend () -> RestoreArchive) {
        selected = null
        _state.value = RestoreUiState(loading = true)
        launchWork { id ->
            val archive = read()
            if (id == requestId) begin(archive)
        }
    }

    fun begin(archive: RestoreArchive) {
        selected = archive
        _state.value = RestoreUiState(archiveName = archive.displayName.orEmpty())
        preview("merge", stale = false)
    }

    fun showInputError(error: CoreError) {
        cancel()
        fail(error)
    }

    fun cancel() {
        requestId++
        work?.cancel()
        work = null
        selected = null
        _state.value = RestoreUiState()
    }

    fun switchMode(mode: String) {
        if (mode != _state.value.mode) preview(mode, stale = false)
    }

    private fun preview(mode: String, stale: Boolean) {
        val archive = selected ?: return
        _state.update { it.copy(mode = mode, review = null, loading = true, stale = stale, error = null) }
        launchWork { id ->
            val snapshot = openBase()
            val summary = maintenance.restorePreview(snapshot, archive.text, mode, archive.identity)
            if (id == requestId) showReview(snapshot, summary, stale)
        }
    }

    fun apply() {
        val archive = selected ?: return
        val state = _state.value
        val review = state.review ?: return
        if (state.loading || review.summary.blocked || state.completion != null) return
        _state.update { it.copy(loading = true, error = null) }
        launchWork { id ->
            val snapshot = openBase()
            if (id != requestId) return@launchWork
            if (snapshot?.generationId != review.generationId) {
                preview(state.mode, stale = true)
                return@launchWork
            }

            val plan = maintenance.restoreApply(snapshot, archive.text, state.mode, archive.identity)
            if (id != requestId) return@launchWork
            if (plan.blocked || plan.token != review.summary.token ||
                plan.writesFingerprint != review.summary.writesFingerprint
            ) {
                showReview(snapshot, plan, stale = true)
                return@launchWork
            }
            val files = snapshot?.files.orEmpty()
            val changedFiles = plan.files.filter { (path, text) -> files[path] != text }
            val candidate = StoreCandidate(files)
            for ((path, text) in changedFiles) candidate.put(path, text)
            val outcome = store.publish(candidate, expectedBase = review.generationId, fingerprint = "restore:${plan.token}")
            if (id != requestId) return@launchWork
            when (outcome) {
                is PublishResult.Published -> {
                    val active = openBase() ?: throw recoveryRequired()
                    if (id == requestId) {
                        _state.update { it.copy(loading = false, completion = RestoreCompletion(active, changedFiles.size)) }
                    }
                }
                PublishResult.StaleBase -> preview(state.mode, stale = true)
                is PublishResult.Rejected -> {
                    if (outcome.issues.any { it.code == "RECOVERY_REQUIRED" }) throw recoveryRequired()
                    fail(CoreError.Read("RESTORE_REJECTED", "store", "The restored store failed validation."))
                }
                is PublishResult.Failed -> {
                    val reopened = store.open()
                    if (id != requestId) return@launchWork
                    if (reopened is OpenResult.Recoverable) throw recoveryRequired()
                    fail(CoreError.Read("RESTORE_FAILED", "store", "The restore could not be written. Try again."))
                }
            }
        }
    }

    private suspend fun openBase(): StorageSnapshot? = when (val opened = store.open()) {
        is OpenResult.Ready -> opened.snapshot
        OpenResult.Empty -> null
        is OpenResult.Recoverable -> throw recoveryRequired()
    }

    private fun recoveryRequired() = CoreError.Read("RECOVERY_REQUIRED", "store", "Recover saved data before restoring a backup.")

    private fun showReview(snapshot: StorageSnapshot?, summary: RestoreSummary, stale: Boolean) {
        _state.update {
            it.copy(
                mode = summary.mode,
                review = RestoreReview(snapshot?.generationId, summary.copy(files = emptyMap())),
                error = null,
                loading = false,
                stale = stale,
            )
        }
    }

    private fun fail(error: CoreError) {
        _state.update {
            it.copy(loading = false, review = it.review.takeUnless { error.code == "RECOVERY_REQUIRED" }, error = error)
        }
    }

    companion object {
        fun factory(dependencies: AppDependencies): ViewModelProvider.Factory = viewModelFactory {
            initializer { RestoreViewModel(maintenance = MaintenanceBridge(), store = dependencies.store) }
        }
    }
}
