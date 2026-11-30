package com.westmouthbay.useorlose.calendar

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import android.content.Context
import android.content.Intent
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.MonthReportResult
import com.westmouthbay.useorlose.share.ReportExporter
import com.westmouthbay.useorlose.share.monthReportPage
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
import java.time.LocalDate
import java.util.UUID

/** The on-screen Month report state (I15). */
data class MonthReportUiState(
    val result: MonthReportResult? = null,
    val loading: Boolean = false,
    val error: CoreError? = null,
    val shareIntent: Intent? = null,
    val shareError: Boolean = false,
)

/**
 * The Month report (T-REP-MONTH-01): the selected month's pay periods with
 * earned/used/close and Today's balances, plus the PDF/PNG Sharesheet
 * handoff (T-REP-SHARE-01). A failed render offers Retry without opening
 * the Sharesheet.
 */
class MonthReportViewModel(
    private val bridge: com.westmouthbay.useorlose.core.CoreRead,
    private val store: StoreCoordinator,
    private val exporter: ReportExporter,
    private val application: Context,
    private val providedScope: CoroutineScope? = null,
) : ViewModel() {

    private val scope: CoroutineScope by lazy { providedScope ?: viewModelScope }

    private val _state = MutableStateFlow(MonthReportUiState())
    val state: StateFlow<MonthReportUiState> = _state.asStateFlow()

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

    fun begin(year: Int, month: Int, localDate: LocalDate) {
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
            val result = runCatching { bridge.monthReport(snapshot, year, month, localDate) }
            _state.update {
                it.copy(
                    result = result.getOrNull(),
                    loading = false,
                    error = result.exceptionOrNull()?.let { throwable ->
                        if (throwable is CoreError) throwable else CoreError.Unexpected(throwable.message ?: "report", throwable)
                    },
                )
            }
        }
    }

    /** Renders the current report and hands the Sharesheet intent to the UI. */
    fun share(format: ShareFormat) {
        val current = _state.value.result ?: return
        _state.update { it.copy(shareError = false, shareIntent = null) }
        launchWork {
            val fileName = when (format) {
                ShareFormat.PDF -> "use-or-lose-${current.year}-${current.month.toString().padStart(2, '0')}.pdf"
                ShareFormat.PNG -> "use-or-lose-${current.year}-${current.month.toString().padStart(2, '0')}.png"
            }
            val outcome = runCatching {
                val page = monthReportPage(current, application)
                val file = when (format) {
                    ShareFormat.PDF -> exporter.renderPdf(page, fileName)
                    ShareFormat.PNG -> exporter.renderPng(page, fileName)
                }
                ReportExporter.chooser(application, exporter.shareUri(file), R.string.share_chooser_title)
            }
            _state.update {
                it.copy(
                    shareIntent = outcome.getOrNull(),
                    shareError = outcome.isFailure,
                )
            }
        }
    }

    fun consumeShareIntent() {
        _state.update { it.copy(shareIntent = null) }
    }

    enum class ShareFormat { PDF, PNG }

    companion object {
        fun factory(dependencies: AppDependencies): ViewModelProvider.Factory = viewModelFactory {
            initializer {
                MonthReportViewModel(
                    bridge = dependencies.bridge,
                    store = dependencies.store,
                    exporter = ReportExporter(requireNotNull(dependencies.appContext) { "No application context." }),
                    application = requireNotNull(dependencies.appContext) { "No application context." },
                )
            }
        }
    }
}
