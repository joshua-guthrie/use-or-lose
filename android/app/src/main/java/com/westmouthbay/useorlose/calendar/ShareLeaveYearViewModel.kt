package com.westmouthbay.useorlose.calendar

import android.content.Context
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.MaintenanceBridge
import com.westmouthbay.useorlose.core.MaintenanceRead
import com.westmouthbay.useorlose.share.ReportExporter
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorageSnapshot
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import org.json.JSONObject
import java.io.File
import java.time.LocalDate
import java.util.UUID

enum class ShareYearStep {
    LOADING,
    PICKING,
    PREPARING,
    UNAVAILABLE,
    ERROR,
}

data class ShareLeaveYearOption(
    val year: Int,
    val start: LocalDate,
    val end: LocalDate,
)

/** One prepared attachment, claimable exactly once by the live host. */
data class PreparedAttachment(
    val attempt: Long,
    val year: Int,
    val file: File,
    val intent: android.content.Intent,
)

data class ShareLeaveYearUiState(
    val step: ShareYearStep = ShareYearStep.LOADING,
    val options: List<ShareLeaveYearOption> = emptyList(),
    val selectedYear: Int? = null,
    /** The generation the option list was read from. */
    val listBase: String? = null,
    val stale: Boolean = false,
    val prepared: PreparedAttachment? = null,
    val preparedClaimed: Boolean = false,
    val error: CoreError? = null,
)

/**
 * The Share leave year flow (A6): pick one stored year from a verified
 * Ready snapshot, export its ledger through the shared SC2 encoder, and
 * hand the host one immutable attachment per attempt. Nothing here writes
 * to the store, and no selection or launch event survives a cold start.
 */
class ShareLeaveYearViewModel(
    private val maintenance: MaintenanceRead,
    private val store: StoreCoordinator,
    private val cacheRoot: File,
    private val shareUri: (File) -> android.content.Intent,
    private val revokeReadGrant: (File) -> Unit,
    private val providedScope: CoroutineScope? = null,
) : ViewModel() {

    private val scope: CoroutineScope by lazy { providedScope ?: viewModelScope }
    private val _state = MutableStateFlow(ShareLeaveYearUiState())
    val state: StateFlow<ShareLeaveYearUiState> = _state.asStateFlow()
    private val cacheMutex = Mutex()
    private var attempt = 0L
    private var requestId = 0
    private var work: Job? = null
    private var loadedEntry: Any? = null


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
                    fail(if (error is CoreError) error else CoreError.Unexpected("The leave year could not be shared.", error))
                }
            }
        }
        work = job
        job.start()
    }

    /** Test-only: wait for launched work to finish. */
    suspend fun awaitIdle() {
        while (true) {
            val current = work ?: return
            current.join()
            if (current === work) return
        }
    }

    /**
     * Load the year list for the current entry. Returning to the same
     * back-stack entry keeps the live state across rotation without a
     * reload; a fresh entry loads anew.
     */
    fun load(entryId: Any? = null) {
        if (entryId != null && entryId == loadedEntry) return
        loadedEntry = entryId
        _state.update { ShareLeaveYearUiState(step = ShareYearStep.LOADING) }
        launchWork { id ->
            val snapshot = store.open()
            if (id != requestId) return@launchWork
            when (snapshot) {
                is OpenResult.Ready -> showOptions(snapshot.snapshot)
                OpenResult.Empty -> _state.update { it.copy(step = ShareYearStep.UNAVAILABLE) }
                is OpenResult.Recoverable -> fail(
                    CoreError.Read("RECOVERY_REQUIRED", "store", "Recover saved data before sharing a leave year."),
                )
            }
        }
    }

    private fun showOptions(snapshot: StorageSnapshot) {
        val canonicalYear = Regex("""leave_years/(\d{4})\.json""")
        val options = snapshot.files.entries
            .mapNotNull { (name, text) ->
                val match = canonicalYear.matchEntire(name) ?: return@mapNotNull null
                val year = match.groupValues[1].toInt()
                val ledger = runCatching { JSONObject(text) }.getOrNull() ?: return@mapNotNull null
                if (ledger.optInt("leave_year", -1) != year) return@mapNotNull null
                val start = runCatching { LocalDate.parse(ledger.getString("leave_year_start")) }.getOrNull()
                    ?: return@mapNotNull null
                val end = runCatching { LocalDate.parse(ledger.getString("leave_year_end")) }.getOrNull()
                    ?: return@mapNotNull null
                ShareLeaveYearOption(year, start, end)
            }
            .sortedByDescending { it.year }
        _state.update {
            it.copy(
                step = if (options.isEmpty()) ShareYearStep.UNAVAILABLE else ShareYearStep.PICKING,
                options = options,
                selectedYear = null,
                listBase = snapshot.generationId,
                stale = false,
                error = null,
                prepared = null,
                preparedClaimed = false,
            )
        }
    }

    fun onSelectYear(year: Int) {
        if (_state.value.options.none { it.year == year }) return
        _state.update { it.copy(selectedYear = year, stale = false, error = null) }
    }

    fun share() {
        val state = _state.value
        val year = state.selectedYear ?: return
        val base = state.listBase ?: return
        if (state.step == ShareYearStep.PREPARING || state.prepared != null) return
        _state.update { it.copy(step = ShareYearStep.PREPARING, error = null, stale = false) }
        launchWork { id ->
            val snapshot = store.open()
            if (id != requestId) return@launchWork
            if (snapshot !is OpenResult.Ready) {
                if (snapshot is OpenResult.Recoverable) throw recoveryRequired()
                fail(CoreError.Read("STORE_UNAVAILABLE", "store", "The store cannot be read."))
                return@launchWork
            }
            if (snapshot.snapshot.generationId != base) {
                showOptions(snapshot.snapshot)
                _state.update { it.copy(stale = true, step = ShareYearStep.PICKING) }
                return@launchWork
            }
            val text = maintenance.leaveYearExport(snapshot.snapshot, year)
            if (id != requestId) return@launchWork
            val attachment = prepareAttachment(year, text)
            if (id != requestId) {
                discardAttachment(attachment)
                return@launchWork
            }
            _state.update {
                it.copy(step = ShareYearStep.PICKING, prepared = attachment, preparedClaimed = false)
            }
        }
    }

    /** Retry the same selection with a fresh attempt and file. */
    fun retry() {
        val state = _state.value
        if (state.step == ShareYearStep.ERROR && state.options.isEmpty()) {
            load()
        } else if (state.selectedYear != null) {
            share()
        } else {
            load()
        }
    }

    fun cancel() {
        attempt++
        loadedEntry = null
        val prepared = _state.value.prepared
        if (prepared != null && !_state.value.preparedClaimed) {
            discardAttachment(prepared)
        }
        _state.value = ShareLeaveYearUiState()
    }

    /** The live host claims the prepared attachment exactly once. */
    fun consumePrepared(attemptId: Long): PreparedAttachment? {
        val state = _state.value
        val prepared = state.prepared ?: return null
        if (prepared.attempt != attemptId || state.preparedClaimed) return null
        _state.update { it.copy(preparedClaimed = true) }
        return prepared
    }

    /** The chooser could not open: discard the claimed copy and offer Retry. */
    fun onLaunchFailed(attachment: PreparedAttachment) {
        if (_state.value.prepared?.attempt != attachment.attempt) return
        discardAttachment(attachment)
        _state.update { it.copy(prepared = null, preparedClaimed = false) }
        fail(CoreError.Read("SHARE_UNAVAILABLE", null, "The Sharesheet could not open."))
    }

    private fun fail(error: CoreError) {
        _state.update { it.copy(step = ShareYearStep.ERROR, error = error, stale = false) }
    }

    private fun recoveryRequired() = CoreError.Read("RECOVERY_REQUIRED", "store", "Recover saved data before sharing a leave year.")

    private suspend fun prepareAttachment(year: Int, text: String): PreparedAttachment = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
        val currentAttempt = ++attempt
        val directory = cacheMutex.withLock {
            pruneToLimit()
            val ordinal = nextOrdinal()
            val dir = File(cacheRoot, "%04d-%s".format(ordinal, UUID.randomUUID()))
            check(dir.mkdirs()) { "Cannot create the leave-year export directory." }
            dir
        }
        val temp = File(directory, ".use-or-lose-leave-year-$year.json.tmp")
        try {
            temp.writeText(text, Charsets.UTF_8)
            val file = File(directory, "use-or-lose-leave-year-$year.json")
            check(temp.renameTo(file)) { "Cannot finalize the leave-year attachment." }
            PreparedAttachment(currentAttempt, year, file, shareUri(file))
        } catch (error: Exception) {
            runCatching { temp.delete() }
            runCatching { directory.delete() }
            throw error
        }
    }

    private fun nextOrdinal(): Int {
        val ordinals = cacheRoot.listFiles()
            ?.mapNotNull { it.name.take(4).toIntOrNull() }
            ?.sortedDescending()
            .orEmpty()
        return (ordinals.firstOrNull() ?: 0) + 1
    }

    /** At most five export directories, including the in-flight one. */
    private suspend fun pruneToLimit() {
        cacheRoot.mkdirs()
        val entries = cacheRoot.listFiles().orEmpty()
        // Remove incomplete leftovers (temp files or empty directories).
        for (entry in entries) {
            if (entry.isFile || (entry.listFiles()?.isEmpty() == true)) {
                runCatching { entry.deleteRecursively() }
            }
        }
        val complete = entries.filter { it.isDirectory && it.listFiles()?.any { f -> f.name.endsWith(".json") } == true }
            .sortedByDescending { it.name }
        for (evicted in complete.drop(4)) {
            revokeGrants(evicted)
            check(evicted.deleteRecursively()) { "Cannot prune the leave-year export cache." }
        }
    }

    private fun revokeGrants(directory: File) {
        directory.listFiles().orEmpty().forEach { file ->
            runCatching { revokeReadGrant(file) }
        }
    }

    private fun discardAttachment(attachment: PreparedAttachment) {
        if (!cacheMutex.tryLock()) return
        try {
            runCatching { revokeReadGrant(attachment.file) }
            runCatching { attachment.file.delete() }
            runCatching { attachment.file.parentFile?.delete() }
        } finally {
            cacheMutex.unlock()
        }
    }

    companion object {
        fun factory(dependencies: AppDependencies): ViewModelProvider.Factory = viewModelFactory {
            initializer {
                val context = requireNotNull(dependencies.appContext) { "No application context." }
                val exporter = ReportExporter(context)
                ShareLeaveYearViewModel(
                    maintenance = MaintenanceBridge(),
                    store = dependencies.store,
                    cacheRoot = File(context.cacheDir, "leave-year-share"),
                    shareUri = exporter::shareUri,
                    revokeReadGrant = exporter::revokeReadGrant,
                )
            }
        }
    }
}
