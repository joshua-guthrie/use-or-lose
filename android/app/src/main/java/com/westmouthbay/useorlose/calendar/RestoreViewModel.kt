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
import com.westmouthbay.useorlose.core.RestoreConfigProvenance
import com.westmouthbay.useorlose.core.RestoreSummary
import com.westmouthbay.useorlose.core.RestoreWriteOrigin
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StorageSnapshot
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StoreDigest
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.security.MessageDigest
import java.time.ZoneId
import java.util.UUID

/** The immutable reviewed restore plan, bound to its store generation. */
data class RestoreReview(
    val generationId: String?,
    val summary: RestoreSummary,
    val archiveIdentity: String,
    val mode: String,
    val defaultZoneId: String?,
    val writeHashes: Map<String, String>,
    val writeOrigins: Map<String, RestoreWriteOrigin>,
)

/** One verified restore commit, consumed exactly once by the host. */
data class RestoreCompletion(
    val requestId: Int,
    val snapshot: StorageSnapshot,
    val changedFiles: Int,
    val defaultsAdded: Boolean,
)

data class RestoreUiState(
    val archiveName: String? = null,
    val mode: String = "merge",
    val review: RestoreReview? = null,
    val loading: Boolean = false,
    val stale: Boolean = false,
    val error: CoreError? = null,
    val completion: RestoreCompletion? = null,
    /** year -> "replace" | "merge_as_new_data" | "skip" (basis decisions). */
    val basisResolutions: Map<Int, String> = emptyMap(),
    val confirmingReplace: Boolean = false,
)

/**
 * Reviews an exact archive selection against a verified Empty or Ready base,
 * regenerates the plan on apply, independently verifies the returned write
 * set, and publishes exactly once. A verified Empty commit that staged
 * defaults produces a single [RestoreCompletion.defaultsAdded] event.
 */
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

    /** The device zone, sampled fresh for an Empty base; null on Ready. */
    private fun zoneFor(snapshot: StorageSnapshot?): String? =
        if (snapshot == null) ZoneId.systemDefault().id else null

    private fun preview(mode: String, stale: Boolean, resolutions: Map<Int, String> = emptyMap()) {
        val archive = selected ?: return
        _state.update {
            it.copy(mode = mode, basisResolutions = resolutions, review = null, loading = true, stale = stale, error = null)
        }
        launchWork { id ->
            val snapshot = openBase()
            val summary = maintenance.restorePreview(
                snapshot,
                archive.text,
                mode,
                archive.identity,
                zoneFor(snapshot),
                resolutions,
            )
            if (id == requestId) showReview(snapshot, archive.identity, mode, summary, stale)
        }
    }

    /** Re-plans with the updated resolutions after a user choice. */
    fun chooseBasis(year: Int, action: String) {
        val summary = _state.value.review?.summary ?: return
        if (!summary.needsDecision) return
        val resolutions = _state.value.basisResolutions + (year to action)
        preview(_state.value.mode, stale = false, resolutions = resolutions)
    }

    /** Public apply entry point from the Apply button. */
    fun requestApply() {
        val state = _state.value
        val summary = state.review?.summary ?: return
        if (state.loading || summary.blocked || summary.needsDecision || state.completion != null) return
        if (state.basisResolutions.values.any { it == "replace" }) {
            _state.update { it.copy(confirmingReplace = true) }
        } else {
            apply()
        }
    }

    fun confirmReplace() {
        if (!_state.value.confirmingReplace) return
        _state.update { it.copy(confirmingReplace = false) }
        apply()
    }

    fun dismissReplaceConfirm() {
        _state.update { it.copy(confirmingReplace = false) }
    }

    fun apply() {
        val archive = selected ?: return
        val state = _state.value
        val review = state.review ?: return
        if (state.loading || review.summary.blocked || review.summary.needsDecision || state.completion != null) return
        _state.update { it.copy(loading = true, error = null) }
        launchWork { id ->
            val snapshot = openBase()
            if (id != requestId) return@launchWork
            if (snapshot?.generationId != review.generationId) {
                preview(state.mode, stale = true)
                return@launchWork
            }
            val zone = zoneFor(snapshot)
            val plan = maintenance.restoreApply(
                snapshot,
                archive.text,
                review.mode,
                archive.identity,
                zone,
                state.basisResolutions,
            )
            if (id != requestId) return@launchWork
            if (plan.blocked || plan.token != review.summary.token ||
                plan.writesFingerprint != review.summary.writesFingerprint ||
                plan.writeHashes != review.writeHashes ||
                plan.writeOrigins != review.writeOrigins ||
                plan.archiveIdentity != review.archiveIdentity ||
                plan.currentIdentity != review.summary.currentIdentity ||
                plan.defaultZoneId != review.defaultZoneId
            ) {
                showReview(snapshot, archive.identity, review.mode, plan, stale = true)
                return@launchWork
            }
            // Independently hash every returned file and require the exact
            // reviewed keys, digests and origins.
            val hashes = plan.files.mapValues { (_, text) -> sha256(text) }
            if (hashes != review.writeHashes || plan.files.keys != review.writeHashes.keys) {
                showReview(snapshot, archive.identity, review.mode, plan, stale = true)
                return@launchWork
            }
            val currentFiles = snapshot?.files.orEmpty()
            val changedFiles = plan.files.filter { (path, text) -> currentFiles[path] != text }
            if (changedFiles.isEmpty()) {
                // A verified no-op: complete with the exact reopened base,
                // without publication or a defaults acknowledgment.
                val base = snapshot ?: throw recoveryRequired()
                if (id == requestId) {
                    _state.update {
                        it.copy(loading = false, completion = RestoreCompletion(id, base, 0, defaultsAdded = false))
                    }
                }
                return@launchWork
            }
            val candidate = StoreCandidate(currentFiles)
            for ((path, text) in changedFiles) candidate.put(path, text)
            val expectedGenerationId = StoreDigest.treeOfStrings(candidate.files())
            val fingerprint = "restore:${review.summary.token}:${UUID.randomUUID()}"
            val outcome = store.publish(candidate, expectedBase = review.generationId, fingerprint = fingerprint)
            if (id != requestId) return@launchWork
            when (outcome) {
                is PublishResult.Published -> {
                    // The published generation must be exactly the expected
                    // verified candidate (SC3-D2-04).
                    if (outcome.generationId != expectedGenerationId) {
                        fail(CoreError.Read("RESTORE_FAILED", "store", "The published restore did not match the reviewed write set."))
                        return@launchWork
                    }
                    val verified = store.verifyPublishedRestore(
                        expectedGenerationId,
                        fingerprint,
                        retryPointerDirectorySync = false,
                    )
                    if (id != requestId) return@launchWork
                    when (verified) {
                        is OpenResult.Ready -> complete(id, verified.snapshot, changedFiles.size, review)
                        else -> failOrRecover(verified)
                    }
                }
                PublishResult.StaleBase -> preview(review.mode, stale = true)
                is PublishResult.Rejected -> {
                    if (outcome.issues.any { it.code == "RECOVERY_REQUIRED" }) throw recoveryRequired()
                    fail(CoreError.Read("RESTORE_REJECTED", "store", "The restored store failed validation."))
                }
                is PublishResult.Failed -> {
                    val verified = store.verifyPublishedRestore(
                        expectedGenerationId,
                        fingerprint,
                        retryPointerDirectorySync = true,
                    )
                    if (id != requestId) return@launchWork
                    when (verified) {
                        is OpenResult.Ready -> complete(id, verified.snapshot, changedFiles.size, review)
                        else -> failOrRecover(verified)
                    }
                }
            }
        }
    }

    private fun complete(requestId: Int, snapshot: StorageSnapshot, changedFiles: Int, review: RestoreReview) {
        val defaultsAdded = review.summary.defaultsStaged &&
            review.summary.configProvenance == RestoreConfigProvenance.DEFAULTS_STAGED &&
            review.writeOrigins["config.json"] == RestoreWriteOrigin.DEFAULTS_STAGED &&
            changedFiles > 0
        _state.update {
            it.copy(
                loading = false,
                completion = RestoreCompletion(requestId, snapshot, changedFiles, defaultsAdded),
            )
        }
    }

    private fun failOrRecover(verified: OpenResult?) {
        if (verified is OpenResult.Recoverable) throw recoveryRequired()
        fail(CoreError.Read("RESTORE_FAILED", "store", "The restore could not be written. Try again."))
    }

    /**
     * Take the live completion once and clear it. Returns null after
     * consumption, cancellation or supersession (main-thread callers only).
     */
    fun consumeCompletion(requestId: Int): RestoreCompletion? {
        val completion = _state.value.completion ?: return null
        if (completion.requestId != requestId) return null
        _state.update { it.copy(completion = null) }
        return completion
    }

    private suspend fun openBase(): StorageSnapshot? = when (val opened = store.open()) {
        is OpenResult.Ready -> opened.snapshot
        OpenResult.Empty -> null
        is OpenResult.Recoverable -> throw recoveryRequired()
    }

    private fun recoveryRequired() = CoreError.Read("RECOVERY_REQUIRED", "store", "Recover saved data before restoring a backup.")

    private fun showReview(
        snapshot: StorageSnapshot?,
        archiveIdentity: String,
        mode: String,
        summary: RestoreSummary,
        stale: Boolean,
    ) {
        _state.update {
            it.copy(
                mode = summary.mode,
                review = RestoreReview(
                    generationId = snapshot?.generationId,
                    summary = summary.copy(files = emptyMap()),
                    archiveIdentity = archiveIdentity,
                    mode = mode,
                    defaultZoneId = summary.defaultZoneId,
                    writeHashes = summary.writeHashes,
                    writeOrigins = summary.writeOrigins,
                ),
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

    private fun sha256(text: String): String =
        MessageDigest.getInstance("SHA-256").digest(text.toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it.toInt() and 0xFF) }

    companion object {
        fun factory(dependencies: AppDependencies): ViewModelProvider.Factory = viewModelFactory {
            initializer { RestoreViewModel(maintenance = MaintenanceBridge(), store = dependencies.store) }
        }
    }
}
