package com.westmouthbay.useorlose.calendar

import android.content.Context
import android.content.Intent
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.share.ReportExporter
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.StoreCoordinator
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.joinAll
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter

/** The Share backup state (I16). */
data class ShareBackupUiState(
    val ready: Boolean = false,
    val loading: Boolean = false,
    val error: CoreError? = null,
    val shareIntent: Intent? = null,
    val shareError: Boolean = false,
)

/**
 * The Share backup workflow (T-DATA-SHARE-01): the schema-v1 portable
 * archive of the complete canonical store, rendered into the app-private
 * share cache and handed to the Sharesheet as `application/json`. The
 * active ledger is never modified; old backup artifacts are purged beyond
 * the five most recent.
 */
class ShareBackupViewModel(
    private val bridge: com.westmouthbay.useorlose.core.CoreRead,
    private val store: StoreCoordinator,
    private val application: Context,
    private val providedScope: CoroutineScope? = null,
) : ViewModel() {

    private val scope: CoroutineScope by lazy { providedScope ?: viewModelScope }

    private val _state = MutableStateFlow(ShareBackupUiState())
    val state: StateFlow<ShareBackupUiState> = _state.asStateFlow()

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

    /** Prepares the archive text from the current generation (read-only). */
    fun prepare(localDate: LocalDate) {
        _state.update { it.copy(loading = true, error = null, ready = false) }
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
                bridge.exportBackup(
                    snapshot,
                    LocalDateTime.now().toString(),
                    "android",
                    localDate,
                )
            }
            if (outcome.isSuccess) {
                archiveText = outcome.getOrThrow()
                _state.update { it.copy(loading = false, ready = true) }
            } else {
                _state.update {
                    it.copy(
                        loading = false,
                        error = outcome.exceptionOrNull()?.let { throwable ->
                            if (throwable is CoreError) throwable else CoreError.Unexpected(throwable.message ?: "backup", throwable)
                        },
                    )
                }
            }
        }
    }

    /**
     * Prepares (if needed) and writes the archive, then hands the Sharesheet
     * intent to the UI. One atomic path so a quick confirm cannot outrun the
     * preparation (T-DATA-SHARE-01).
     */
    fun share() {
        _state.update { it.copy(shareError = false, shareIntent = null, loading = true) }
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
                val text = archiveText ?: bridge.exportBackup(
                    snapshot,
                    LocalDateTime.now().toString(),
                    "android",
                    LocalDate.now(),
                ).also { archiveText = it }
                val stamp = LocalDateTime.now().format(BACKUP_STAMP)
                val fileName = "use-or-lose-backup-$stamp.json"
                val directory = backupDirectory()
                val file = File(directory, fileName)
                file.writeText(text, Charsets.UTF_8)
                purgeOldBackups(directory, keep = MAX_BACKUPS, current = file)
                val exporter = ReportExporter(application)
                ReportExporter.chooser(application, exporter.shareUri(file), R.string.share_backup_chooser)
            }
            _state.update {
                it.copy(
                    ready = true,
                    loading = false,
                    shareIntent = outcome.getOrNull(),
                    shareError = outcome.isFailure,
                )
            }
        }
    }

    fun consumeShareIntent() {
        _state.update { it.copy(shareIntent = null) }
    }

    private fun backupDirectory(): File {
        val directory = File(application.cacheDir, "backup")
        if (!directory.exists()) {
            check(directory.mkdirs()) { "Cannot create the backup cache directory." }
        }
        return directory
    }

    private fun purgeOldBackups(directory: File, keep: Int, current: File) {
        val backups = directory.listFiles { file ->
            file.isFile && file.name.startsWith("use-or-lose-backup-") && file != current
        } ?: emptyArray()
        backups.sortedBy { it.lastModified() }
            .dropLast((keep - 1).coerceAtLeast(0))
            .forEach { it.delete() }
    }

    private var archiveText: String? = null

    companion object {
        private val BACKUP_STAMP: DateTimeFormatter = DateTimeFormatter.ofPattern("yyyyMMdd-HHmmss")
        private const val MAX_BACKUPS = 5

        fun factory(dependencies: AppDependencies): ViewModelProvider.Factory = viewModelFactory {
            initializer {
                ShareBackupViewModel(
                    bridge = dependencies.bridge,
                    store = dependencies.store,
                    application = requireNotNull(dependencies.appContext) { "No application context." },
                )
            }
        }
    }
}
