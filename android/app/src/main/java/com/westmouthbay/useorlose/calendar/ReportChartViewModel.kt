package com.westmouthbay.useorlose.calendar

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.CoreRead
import com.westmouthbay.useorlose.core.HitRegion
import com.westmouthbay.useorlose.core.RenderedArtifact
import com.westmouthbay.useorlose.core.ReportResultEnvelope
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

/**
 * The shared 8B report-chart state: one typed result plus its shared-renderer
 * PNG for the current (family, selector) request. A response for a
 * no-longer-selected request is discarded and never overwrites the state
 * (`T-REP-CUM-01` stale rejection). No report action writes the ledger.
 */
data class ReportChartUiState(
    val family: String = "",
    val year: Int = 0,
    val loading: Boolean = false,
    val error: CoreError? = null,
    val envelope: ReportResultEnvelope? = null,
    val pngBytes: ByteArray? = null,
    val pngSha256: String? = null,
    /** The issue #85 monthly-calendar grid PNG, rendered below the year strip. */
    val monthlyPngBytes: ByteArray? = null,
    val regions: List<HitRegion> = emptyList(),
    val selectedKey: String? = null,
    val entries: List<ReportEntry> = emptyList(),
    val entriesVisible: Boolean = false,
    val shareIntent: android.content.Intent? = null,
    val shareError: Boolean = false,
)

class ReportChartViewModel(
    private val bridge: CoreRead,
    private val store: StoreCoordinator,
    private val application: android.content.Context? = null,
    private val providedScope: CoroutineScope? = null,
) : ViewModel() {

    private val scope: CoroutineScope by lazy { providedScope ?: viewModelScope }

    private val _state = MutableStateFlow(ReportChartUiState())
    val state: StateFlow<ReportChartUiState> = _state.asStateFlow()

    private val trackedJobs = java.util.Collections.synchronizedList(mutableListOf<Job>())
    private var latestRequest = 0L
    private var lastLocalDate: LocalDate? = null

    private fun launchRead(block: suspend () -> Unit) {
        val job = scope.launch { block() }
        trackedJobs += job
        job.invokeOnCompletion { trackedJobs.remove(job) }
    }

    /** Test-only: wait for launched work to finish. */
    suspend fun awaitIdle() {
        while (true) {
            // Copy under the list's own lock: the completion callback can
            // remove a job at any moment, and Kotlin's toList() fast path
            // (size == 1 -> get(0)) races with the removal and throws
            // IndexOutOfBoundsException on an empty list.
            val pending = synchronized(trackedJobs) { trackedJobs.toList() }
            if (pending.isEmpty()) {
                return
            }
            pending.joinAll()
        }
    }

    /** Load one typed result, its PNG, and its hit regions for the request. */
    fun begin(family: String, year: Int, request: JSONObject, localDate: LocalDate) {
        val generation = ++latestRequest
        lastLocalDate = localDate
        _state.update {
            it.copy(
                family = family,
                year = year,
                loading = true,
                error = null,
                regions = emptyList(),
                selectedKey = null,
                entries = emptyList(),
                entriesVisible = false,
                monthlyPngBytes = null,
            )
        }
        launchRead {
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
                return@launchRead
            }
            val outcome = runCatching {
                val envelope = bridge.reportResult(snapshot, request, localDate)
                val payload = JSONObject()
                    .put("family", envelope.family)
                    .put("profile", envelope.profile)
                    .put("renderer_version", envelope.rendererVersion)
                    .put("assets_version", envelope.assetsVersion)
                    .put("result", envelope.result)
                val artifact = bridge.renderArtifact(JSONObject().put("format", "png").put("payload", payload))
                val hitRegions = bridge.renderHitRegions(JSONObject().put("payload", payload))
                // Issue #85: the year heatmap also renders the 3x4 monthly
                // grid below it (a second PNG).
                val monthly = if (family == "heatmap" && request.optString("view", "year") == "year") {
                    val monthlyRequest = JSONObject(request.toString()).put("view", "monthly")
                    val monthlyEnvelope = bridge.reportResult(snapshot, monthlyRequest, localDate)
                    val monthlyPayload = JSONObject()
                        .put("family", monthlyEnvelope.family)
                        .put("profile", monthlyEnvelope.profile)
                        .put("renderer_version", monthlyEnvelope.rendererVersion)
                        .put("assets_version", monthlyEnvelope.assetsVersion)
                        .put("result", monthlyEnvelope.result)
                    bridge.renderArtifact(JSONObject().put("format", "png").put("payload", monthlyPayload)).bytes
                } else {
                    null
                }
                HeatmapArtifacts(envelope, artifact, hitRegions.regions, monthly)
            }
            if (generation != latestRequest) {
                return@launchRead
            }
            outcome.fold(
                onSuccess = { artifacts ->
                    _state.update {
                        it.copy(
                            envelope = artifacts.envelope,
                            pngBytes = artifacts.artifact.bytes,
                            pngSha256 = artifacts.artifact.sha256,
                            regions = artifacts.regions,
                            monthlyPngBytes = artifacts.monthly,
                            loading = false,
                            error = null,
                        )
                    }
                },
                onFailure = { error ->
                    _state.update {
                        it.copy(envelope = null, pngBytes = null, pngSha256 = null, monthlyPngBytes = null, loading = false, error = error.toCoreError())
                    }
                },
            )
        }
    }

    private data class HeatmapArtifacts(
        val envelope: ReportResultEnvelope,
        val artifact: RenderedArtifact,
        val regions: List<HitRegion>,
        val monthly: ByteArray?,
    )

    private fun Throwable.toCoreError(): CoreError = when (this) {
        is CoreError -> this
        else -> CoreError.Unexpected(message ?: javaClass.simpleName, this)
    }

    /**
     * 8C: write the currently displayed PNG (the shared renderer's exact
     * bytes) to a new report-share copy and hand the Sharesheet intent to
     * the UI. The visible filename is `use-or-lose-{family}-{year}.png`.
     * Failure sets [ReportChartUiState.shareError] so the screen can offer
     * Retry without opening the chooser.
     */
    fun sharePng() {
        val application = this.application ?: return
        val state = _state.value
        val bytes = state.pngBytes ?: return
        val monthly = state.monthlyPngBytes
        _state.update { it.copy(shareError = false, shareIntent = null) }
        launchRead {
            val outcome = runCatching {
                val cache = com.westmouthbay.useorlose.share.ReportShareCache(application)
                if (monthly != null) {
                    // Issue #85: share the year strip and the monthly grid
                    // together as two attachments.
                    val yearName = "use-or-lose-${state.family}-${state.year}.png"
                    val monthlyName = "use-or-lose-${state.family}-monthly-${state.year}.png"
                    val yearFile = cache.write(bytes, "png", yearName)
                    val monthlyFile = cache.write(monthly, "png", monthlyName)
                    com.westmouthbay.useorlose.share.shareChooser(
                        application,
                        com.westmouthbay.useorlose.share.reportShareIntentMultiple(
                            application,
                            listOf(yearFile, monthlyFile),
                            listOf(yearName, monthlyName),
                            "image/png",
                        ),
                        com.westmouthbay.useorlose.R.string.share_chooser_title,
                    )
                } else {
                    val visibleName = "use-or-lose-${state.family}-${state.year}.png"
                    val file = cache.write(bytes, "png", visibleName)
                    com.westmouthbay.useorlose.share.shareChooser(
                        application,
                        com.westmouthbay.useorlose.share.reportShareIntent(application, file, visibleName, "image/png"),
                        com.westmouthbay.useorlose.R.string.share_chooser_title,
                    )
                }
            }
            _state.update {
                it.copy(
                    shareIntent = outcome.getOrNull(),
                    shareError = outcome.isFailure,
                )
            }
        }
    }

    /**
     * Issue #83: render the pay-period report to its vector PDF and hand the
     * Sharesheet intent to the UI. The filename is
     * `use-or-lose-pay-period-{year}.pdf`. The payload is rebuilt from the
     * stored envelope (the same envelope the PNG render used).
     */
    fun sharePdf() {
        val application = this.application ?: return
        val state = _state.value
        val envelope = state.envelope ?: return
        val visibleName = "use-or-lose-pay-period-${state.year}.pdf"
        _state.update { it.copy(shareError = false, shareIntent = null) }
        launchRead {
            val outcome = runCatching {
                val payload = JSONObject()
                    .put("family", envelope.family)
                    .put("profile", envelope.profile)
                    .put("renderer_version", envelope.rendererVersion)
                    .put("assets_version", envelope.assetsVersion)
                    .put("result", envelope.result)
                val artifact = bridge.renderArtifact(
                    JSONObject().put("format", "pay_period_pdf").put("payload", payload),
                )
                val cache = com.westmouthbay.useorlose.share.ReportShareCache(application)
                val file = cache.write(artifact.bytes, "pdf", visibleName)
                com.westmouthbay.useorlose.share.shareChooser(
                    application,
                    com.westmouthbay.useorlose.share.reportShareIntent(application, file, visibleName, "application/pdf"),
                    com.westmouthbay.useorlose.R.string.share_chooser_title,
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

    /** Clears the one-shot Sharesheet handoff after the UI launches it. */
    fun consumeShareIntent() {
        _state.update { it.copy(shareIntent = null) }    }

    /**
     * Row 8 tap wiring: resolve the tapped region key to its contributor
     * rows (admission brief §2.2) and open the read-only entries screen.
     * Keys with no typed-result identity are ignored (the screen only
     * forwards keys from the returned [HitRegion] list). A selection change
     * mid-resolve discards the stale response.
     *
     * Issue #101: the chart tap layer that called this was replaced by the
     * full-screen pinch-zoom viewer, so no report surface reaches it today.
     * The resolver stays (JVM-tested) for any future data surface.
     */
    fun onRegionTapped(key: String) {
        val state = _state.value
        val envelope = state.envelope ?: return
        val localDate = lastLocalDate ?: return
        if (!ReportTapMapping.hasIdentity(state.family, key, envelope.result)) {
            return
        }
        _state.update { it.copy(selectedKey = key, entriesVisible = true, entries = emptyList()) }
        launchRead {
            val snapshot = (store.open() as? OpenResult.Ready)?.snapshot
            if (snapshot == null) {
                _state.update { current ->
                    if (current.selectedKey != key) current else current.copy(entries = emptyList())
                }
                return@launchRead
            }
            val outcome = runCatching {
                when (state.family) {
                    "balance" -> {
                        val reports = bridge.reports(snapshot, state.year, localDate)
                        val rows = bridge.history(snapshot, reports.start, reports.end, localDate).rows
                        ReportTapMapping.balanceEntries(envelope.result, rows)
                    }
                    else -> ReportTapMapping.entriesFor(
                        state.family,
                        key,
                        envelope.result,
                    ) { start, end -> bridge.history(snapshot, start, end, localDate).rows }
                }
            }
            outcome.fold(
                onSuccess = { entries ->
                    _state.update { current ->
                        if (current.selectedKey != key) current
                        else current.copy(entries = entries, entriesVisible = true)
                    }
                },
                onFailure = {
                    _state.update { current ->
                        if (current.selectedKey != key) current
                        else current.copy(entries = emptyList(), entriesVisible = true)
                    }
                },
            )
        }
    }

    /** Hide the entries screen; the selected region stays highlighted. */
    fun dismissEntries() {
        _state.update { it.copy(entriesVisible = false) }
    }

    companion object {
        fun factory(dependencies: AppDependencies): ViewModelProvider.Factory = viewModelFactory {
            initializer {
                ReportChartViewModel(
                    bridge = dependencies.bridge,
                    store = dependencies.store,
                    application = dependencies.appContext,
                )
            }
        }
    }
}
