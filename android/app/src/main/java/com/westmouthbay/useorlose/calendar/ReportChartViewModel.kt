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
    val regions: List<HitRegion> = emptyList(),
    val selectedKey: String? = null,
    val entries: List<ReportEntry> = emptyList(),
    val entriesVisible: Boolean = false,
    val shareIntent: android.content.Intent? = null,
    val shareError: Boolean = false,
    /** Issue #109: the 2x hi-res render used by the zoom viewer and Share. */
    val zoomBytes: ByteArray? = null,
    val zoomLoading: Boolean = false,
    val zoomError: Boolean = false,
    /** The available report years (heatmap year chip). */
    val years: List<Int> = emptyList(),
)

/**
 * True when the zoom viewer is open but has nothing to show and nothing in
 * flight: the hi-res render must be (re-)requested. Issue #142: after an
 * activity recreation the saved "open" state returns while the in-memory
 * render does not - this condition is what re-triggers it.
 */
internal fun ReportChartUiState.needsZoomRender(): Boolean =
    zoomBytes == null && !zoomLoading && !zoomError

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
                // Issue #109: a new chart selection invalidates the old
                // hi-res zoom/share render.
                zoomBytes = null,
                zoomLoading = false,
                zoomError = false,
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
                // Issue #221: one render_artifact call in the combined
                // format publishes the PNG bytes and their hit regions from
                // the same draw - never a second region-only render that
                // could come from a different draw. A combined success that
                // carries no regions key is a failure, not an empty chart.
                val artifact = bridge.renderArtifact(
                    JSONObject().put("format", "png_with_hit_regions").put("payload", payload),
                )
                HeatmapArtifacts(
                    envelope = envelope,
                    artifact = artifact,
                    regions = checkNotNull(artifact.regions) {
                        "Combined chart render returned no hit regions."
                    },
                )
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
                            loading = false,
                            error = null,
                        )
                    }
                },
                onFailure = { error ->
                    _state.update {
                        it.copy(
                            envelope = null,
                            pngBytes = null,
                            pngSha256 = null,
                            regions = emptyList(),
                            loading = false,
                            error = error.toCoreError(),
                        )
                    }
                },
            )
        }
    }

    private data class HeatmapArtifacts(
        val envelope: ReportResultEnvelope,
        val artifact: RenderedArtifact,
        val regions: List<HitRegion>,
    )

    private fun Throwable.toCoreError(): CoreError = when (this) {
        is CoreError -> this
        else -> CoreError.Unexpected(message ?: javaClass.simpleName, this)
    }

    /** Issue #114: the hi-res profile for the current (family, result) - a
     * true re-render at 4x canvas for the zoomable chart families and 2x for
     * the month graphic (Share only; the month report has no zoom). */
    private fun hiResProfile(family: String, result: JSONObject): String? = when {
        family == "heatmap" && result.optString("view") == "monthly" -> "heatmap-monthly-3456"
        family == "heatmap" -> "analytics-6440"
        family == "balance" || family == "comparison" -> "balance-6440"
        family == "month" -> "month-3840"
        family == "pay_period" -> "pay-period-8800"
        family == "seasonality" || family == "cumulative" -> "analytics-6440"
        else -> null
    }

    /**
     * Issue #109: render the stored envelope at its 2x hi-res profile with
     * the shared renderer. Returns the hi-res PNG bytes, or null when the
     * family has no hi-res profile or the render fails (the caller decides
     * the failure surface).
     */
    private suspend fun renderHiRes(): ByteArray? {
        val state = _state.value
        val envelope = state.envelope ?: return null
        val profile = hiResProfile(state.family, envelope.result) ?: return null
        val payload = JSONObject()
            .put("family", envelope.family)
            .put("profile", profile)
            .put("renderer_version", envelope.rendererVersion)
            .put("assets_version", envelope.assetsVersion)
            .put("result", envelope.result)
        return bridge.renderArtifact(JSONObject().put("format", "png").put("payload", payload)).bytes
    }

    /**
     * Issue #108 follow-up: the heatmap year chip lists the store's
     * available years (the same derivation from the store's leave-year
     * JSON files that the Reports-list selector uses).
     */
    fun loadYears() {
        launchRead {
            val snapshot = (store.open() as? OpenResult.Ready)?.snapshot
            val years = snapshot?.files?.keys
                ?.filter { it.startsWith("leave_years/") && it.endsWith(".json") }
                ?.mapNotNull { it.removePrefix("leave_years/").removeSuffix(".json").toIntOrNull() }
                ?.sorted()
                ?: emptyList()
            _state.update { it.copy(years = years) }
        }
    }

    /**
     * Issue #109: start the hi-res render for the full-screen zoom viewer.
     * The viewer shows a loading state until [ReportChartUiState.zoomBytes]
     * lands (or [ReportChartUiState.zoomError] on failure).
     */
    fun beginZoom() {
        if (_state.value.envelope == null) {
            return
        }
        if (_state.value.zoomBytes != null || _state.value.zoomLoading) {
            return
        }
        _state.update { it.copy(zoomLoading = true, zoomError = false, zoomBytes = null) }
        launchRead {
            val outcome = runCatching { renderHiRes() }
            val bytes = outcome.getOrNull()
            _state.update {
                it.copy(
                    zoomLoading = false,
                    zoomBytes = bytes,
                    zoomError = bytes == null,
                )
            }
        }
    }

    /**
     * 8C: write the currently displayed chart's HI-RES PNG (issue #109, the
     * shared renderer's exact 2x bytes) to a new report-share copy and hand
     * the Sharesheet intent to the UI. The visible filename is
     * `use-or-lose-{family}-{year}.png`. The hi-res bytes are reused when the
     * zoom already rendered them, otherwise they are rendered here. Failure
     * sets [ReportChartUiState.shareError] so the screen can offer Retry
     * without opening the chooser; it never falls back to the standard
     * resolution bytes.
     */
    fun sharePng() {
        val application = this.application ?: return
        val state = _state.value
        if (state.envelope == null) {
            return
        }
        _state.update { it.copy(shareError = false, shareIntent = null) }
        launchRead {
            val outcome = runCatching {
                val bytes = state.zoomBytes ?: renderHiRes()
                checkNotNull(bytes) { "hi-res render failed" }
                val cache = com.westmouthbay.useorlose.share.ReportShareCache(application)
                val visibleName = "use-or-lose-${state.family}-${state.year}.png"
                val file = cache.write(bytes, "png", visibleName)
                com.westmouthbay.useorlose.share.shareChooser(
                    application,
                    com.westmouthbay.useorlose.share.reportShareIntent(application, file, visibleName, "image/png"),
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
