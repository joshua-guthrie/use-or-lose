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
import com.westmouthbay.useorlose.share.ReportShareCache
import com.westmouthbay.useorlose.share.reportShareIntent
import com.westmouthbay.useorlose.share.shareChooser
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.StoreCoordinator
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.joinAll
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.time.LocalDate

/** The on-screen Month report state (8C). */
data class MonthReportUiState(
    val result: MonthReportResult? = null,
    val loading: Boolean = false,
    val error: CoreError? = null,
    /** The months that intersect the selected leave year (8C month selector). */
    val months: List<Int> = emptyList(),
    /** Today, captured when the report was loaded; the PDF balances follow it. */
    val today: LocalDate? = null,
    val shareIntent: Intent? = null,
    val shareError: Boolean = false,
)

/**
 * The Month report (T-REP-MONTH-01, 8C): the selected month's pay periods
 * with earned/used/close and Today's balances, plus the PDF/PNG Sharesheet
 * handoff (T-REP-SHARE-01). Both share formats carry the shared renderer's
 * exact bytes - no re-encode on the phone. A failed render offers Retry
 * without opening the Sharesheet.
 */
class MonthReportViewModel(
    private val bridge: com.westmouthbay.useorlose.core.CoreRead,
    private val store: StoreCoordinator,
    private val application: Context,
    private val providedScope: CoroutineScope? = null,
) : ViewModel() {

    private val scope: CoroutineScope by lazy { providedScope ?: viewModelScope }

    private val _state = MutableStateFlow(MonthReportUiState())
    val state: StateFlow<MonthReportUiState> = _state.asStateFlow()

    private val trackedJobs = java.util.Collections.synchronizedList(mutableListOf<Job>())
    private var latestRequest = 0L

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
        load(year, month, localDate, initial = true)
    }

    /** Switches the report month; both share formats follow the selection. */
    fun selectMonth(year: Int, month: Int, localDate: LocalDate) {
        if (month == _state.value.result?.month && year == _state.value.result?.year) {
            return
        }
        load(year, month, localDate, initial = false)
    }

    private fun load(year: Int, month: Int, localDate: LocalDate, initial: Boolean) {
        val generation = ++latestRequest
        _state.update { it.copy(loading = true, error = null, today = localDate) }
        launchWork {
            val snapshot = (store.open() as? OpenResult.Ready)?.snapshot
            if (snapshot == null) {
                if (generation == latestRequest) {
                    _state.update {
                        it.copy(
                            loading = false,
                            error = CoreError.Read("STORE_UNAVAILABLE", "store", "The store cannot be read."),
                        )
                    }
                }
                return@launchWork
            }
            val months = monthsIntersectingYear(snapshot.files, year)
            val result = runCatching { bridge.monthReport(snapshot, year, month, localDate) }
            if (generation != latestRequest) {
                return@launchWork
            }
            _state.update {
                it.copy(
                    result = result.getOrNull(),
                    months = if (initial) months else it.months,
                    loading = false,
                    error = result.exceptionOrNull()?.let { throwable ->
                        if (throwable is CoreError) throwable else CoreError.Unexpected(throwable.message ?: "report", throwable)
                    },
                )
            }
        }
    }

    /**
     * The months of [year] that intersect the leave year, read from the
     * year's ledger bounds (leave_year_start..leave_year_end). A leave year
     * normally spans two calendar years (issue #58 found the selector stuck
     * on January because the old code compared month numbers only), so the
     * bounds' years pick the in-year first and last month. Falls back to
     * the whole year if the ledger is missing.
     */
    private fun monthsIntersectingYear(files: Map<String, String>, year: Int): List<Int> {
        val raw = files["leave_years/$year.json"] ?: return (1..12).toList()
        val ledger = runCatching { JSONObject(raw) }.getOrNull() ?: return (1..12).toList()
        val start = runCatching { LocalDate.parse(ledger.getString("leave_year_start")) }.getOrNull()
        val end = runCatching { LocalDate.parse(ledger.getString("leave_year_end")) }.getOrNull()
        if (start == null || end == null) {
            return (1..12).toList()
        }
        val first = if (start.year == year) start.monthValue else 1
        val last = if (end.year == year) end.monthValue else 12
        return (first..last).toList()
    }

    /** Renders the shared artifact and hands the Sharesheet intent to the UI. */
    fun share(format: ShareFormat) {
        val current = _state.value.result ?: return
        val today = _state.value.today ?: return
        _state.update { it.copy(shareError = false, shareIntent = null) }
        launchWork {
            val monthText = current.month.toString().padStart(2, '0')
            val outcome = runCatching {
                val snapshot = (store.open() as? OpenResult.Ready)?.snapshot
                    ?: error("The store cannot be read.")
                val bytes: ByteArray
                val extension: String
                val visibleName: String
                val mime: String
                when (format) {
                    ShareFormat.PNG -> {
                        val envelope = bridge.reportResult(
                            snapshot,
                            JSONObject()
                                .put("family", "month")
                                .put("year", current.year)
                                .put("month", current.month)
                                .put("profile", "month-1920"),
                            today,
                        )
                        val payload = JSONObject()
                            .put("family", envelope.family)
                            .put("profile", envelope.profile)
                            .put("renderer_version", envelope.rendererVersion)
                            .put("assets_version", envelope.assetsVersion)
                            .put("result", envelope.result)
                        bytes = bridge.renderArtifact(
                            JSONObject().put("format", "png").put("payload", payload),
                        ).bytes
                        extension = "png"
                        visibleName = "use-or-lose-${current.year}-$monthText.png"
                        mime = "image/png"
                    }
                    ShareFormat.PDF -> {
                        val files = JSONObject()
                        for ((name, text) in snapshot.files) {
                            files.put(name, text)
                        }
                        bytes = bridge.renderArtifact(
                            JSONObject()
                                .put("format", "pdf")
                                .put("files", files)
                                .put("year", current.year)
                                .put("month", current.month)
                                .put("local_date", today.toString()),
                        ).bytes
                        extension = "pdf"
                        visibleName = "use-or-lose-${current.year}-$monthText.pdf"
                        mime = "application/pdf"
                    }
                }
                val cache = ReportShareCache(application)
                val file = cache.write(bytes, extension, visibleName)
                shareChooser(
                    application,
                    reportShareIntent(application, file, visibleName, mime),
                    R.string.share_chooser_title,
                )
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
                    application = requireNotNull(dependencies.appContext) { "No application context." },
                )
            }
        }
    }
}
