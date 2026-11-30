package com.westmouthbay.useorlose.calendar

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.MaintenanceRead
import com.westmouthbay.useorlose.core.RestoreSummary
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
import java.security.MessageDigest
import java.time.LocalDate

/** The restore-review state (I17). */
data class RestoreUiState(
    val archiveText: String? = null,
    val mode: String = "merge",
    val summary: RestoreSummary? = null,
    val loading: Boolean = false,
    val error: CoreError? = null,
    val applied: Boolean = false,
    val appliedSummary: String? = null,
)

/**
 * The Restore backup workflow (T-DATA-RESTORE-01/-02): the shared desktop
 * planner previews Merge/Replace, a conflicting Merge blocks publication,
 * and the apply re-runs the planner against the current generation before
 * the coordinator publishes the writes.
 */
class RestoreViewModel(
    private val maintenance: MaintenanceRead,
    private val store: StoreCoordinator,
    private val providedScope: CoroutineScope? = null,
) : ViewModel() {

    private val scope: CoroutineScope by lazy { providedScope ?: viewModelScope }

    private val _state = MutableStateFlow(RestoreUiState())
    val state: StateFlow<RestoreUiState> = _state.asStateFlow()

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

    /** Feeds the decoded archive text and runs the Merge preview. */
    fun beginWithText(text: String) {
        _state.update { it.copy(archiveText = text, mode = "merge", summary = null, error = null, applied = false) }
        preview("merge")
    }

    fun switchMode(mode: String) {
        if (mode == _state.value.mode) {
            return
        }
        _state.update { it.copy(mode = mode, summary = null, error = null) }
        preview(mode)
    }

    private fun preview(mode: String) {
        val text = _state.value.archiveText ?: return
        _state.update { it.copy(loading = true) }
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
            val outcome = runCatching {
                maintenance.restorePreview(snapshot, text, mode, archiveIdentity(text))
            }
            _state.update {
                it.copy(
                    loading = false,
                    summary = outcome.getOrNull(),
                    error = outcome.exceptionOrNull()?.let { throwable ->
                        if (throwable is CoreError) throwable else CoreError.Unexpected(throwable.message ?: "restore", throwable)
                    },
                )
            }
        }
    }

    /** Applies the reviewed plan through the coordinator (stale-safe). */
    fun apply() {
        val text = _state.value.archiveText ?: return
        val mode = _state.value.mode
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
            val outcome = runCatching {
                val summary = maintenance.restoreApply(snapshot, text, mode, archiveIdentity(text))
                if (summary.blocked) {
                    _state.update { it.copy(loading = false, summary = summary) }
                    return@launchWork
                }
                val candidate = StoreCandidate(snapshot.files)
                for ((name, content) in summary.files) {
                    candidate.put(name, content)
                }
                when (
                    store.publish(
                        candidate,
                        expectedBase = snapshot.generationId,
                        fingerprint = "restore:${summary.token}",
                    )
                ) {
                    is PublishResult.Published -> _state.update {
                        it.copy(
                            loading = false,
                            applied = true,
                            appliedSummary = "${summary.changes.size} files applied",
                        )
                    }
                    is PublishResult.Rejected -> _state.update {
                        it.copy(
                            loading = false,
                            error = CoreError.Read("RESTORE_REJECTED", "store", "The restored store failed validation."),
                        )
                    }
                    is PublishResult.StaleBase -> _state.update {
                        it.copy(
                            loading = false,
                            error = CoreError.Read("STALE_STORE", "store", "The store changed; review the restore again."),
                        )
                    }
                    is PublishResult.Failed -> _state.update {
                        it.copy(
                            loading = false,
                            error = CoreError.Read("RESTORE_FAILED", "store", "The restore could not be written."),
                        )
                    }
                }
            }
            if (outcome.isFailure) {
                _state.update {
                    it.copy(
                        loading = false,
                        error = outcome.exceptionOrNull()?.let { throwable ->
                            if (throwable is CoreError) throwable else CoreError.Unexpected(throwable.message ?: "restore", throwable)
                        },
                    )
                }
            }
        }
    }

    private fun archiveIdentity(text: String): String =
        MessageDigest.getInstance("SHA-256")
            .digest(text.toByteArray(Charsets.UTF_8))
            .joinToString("") { byte -> "%02x".format(byte) }

    companion object {
        fun factory(dependencies: AppDependencies): ViewModelProvider.Factory = viewModelFactory {
            initializer {
                RestoreViewModel(
                    maintenance = com.westmouthbay.useorlose.core.MaintenanceBridge(),
                    store = dependencies.store,
                )
            }
        }
    }
}
