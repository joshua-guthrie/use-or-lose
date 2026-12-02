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
import com.westmouthbay.useorlose.core.CoreRead
import com.westmouthbay.useorlose.share.ReportExporter
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.StoreCoordinator
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter

/** The Share backup state (I16). */
data class ShareBackupUiState(
    val loading: Boolean = false,
    val error: CoreError? = null,
    val shareIntent: Intent? = null,
)

/**
 * The Share backup workflow (T-DATA-SHARE-01): the schema-v1 portable
 * archive of the complete canonical store, rendered into the app-private
 * share cache and handed to the Sharesheet as `application/json`. The
 * active ledger is never modified; old backup artifacts are purged beyond
 * the five most recent.
 */
class ShareBackupViewModel(
    private val bridge: CoreRead,
    private val store: StoreCoordinator,
    private val application: Context,
) : ViewModel() {

    private val _state = MutableStateFlow(ShareBackupUiState())
    val state: StateFlow<ShareBackupUiState> = _state.asStateFlow()

    private var exportJob: Job? = null

    /** Capture and export one verified generation when the notice is confirmed. */
    fun share(localDate: LocalDate) {
        if (_state.value.loading || _state.value.shareIntent != null) return
        _state.value = ShareBackupUiState(loading = true)
        val createdAt = LocalDateTime.now()
        exportJob = viewModelScope.launch {
            try {
                val snapshot = (store.open() as? OpenResult.Ready)?.snapshot
                    ?: throw CoreError.Read("STORE_UNAVAILABLE", "store", "The store cannot be read.")
                val archive = bridge.exportBackup(snapshot, createdAt.toString(), "android", localDate)
                val intent = saveBackup(archive, createdAt)
                ensureActive()
                _state.value = ShareBackupUiState(shareIntent = intent)
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                ensureActive()
                _state.value = ShareBackupUiState(
                    error = if (error is CoreError) error else CoreError.Unexpected("Backup export failed.", error),
                )
            }
        }
    }

    fun cancel() {
        exportJob?.cancel()
        exportJob = null
        _state.value = ShareBackupUiState()
    }

    fun completeHandoff(intent: Intent, started: Boolean) {
        if (_state.value.shareIntent !== intent) return
        _state.value = ShareBackupUiState(
            error = if (started) null else CoreError.Read("SHARE_UNAVAILABLE", null, "The Sharesheet could not open."),
        )
    }

    private suspend fun saveBackup(archive: String, createdAt: LocalDateTime): Intent = withContext(Dispatchers.IO) {
        val directory = File(application.cacheDir, "backup")
        check(directory.isDirectory || directory.mkdirs()) { "Cannot create the backup cache directory." }
        val file = File.createTempFile("$BACKUP_PREFIX${createdAt.format(BACKUP_STAMP)}-", ".json", directory)
        try {
            file.writeText(archive, Charsets.UTF_8)
            ensureActive()
            val exporter = ReportExporter(application)
            val intent = ReportExporter.chooser(application, exporter.shareUri(file), R.string.share_backup_chooser)
            val backups = directory.listFiles { other ->
                other.isFile && other.name.startsWith(BACKUP_PREFIX) && other.extension == "json" && other != file
            }.orEmpty()
            backups.sortedByDescending { it.lastModified() }.drop(MAX_BACKUPS - 1).forEach { expired ->
                exporter.revokeReadGrant(expired)
                expired.delete()
            }
            intent
        } catch (error: Exception) {
            file.delete()
            throw error
        }
    }

    companion object {
        private const val BACKUP_PREFIX = "use-or-lose-backup-"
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
