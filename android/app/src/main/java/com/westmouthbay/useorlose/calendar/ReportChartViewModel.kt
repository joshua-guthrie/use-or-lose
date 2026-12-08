package com.westmouthbay.useorlose.calendar

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.CoreRead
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
)

class ReportChartViewModel(
    private val bridge: CoreRead,
    private val store: StoreCoordinator,
    private val providedScope: CoroutineScope? = null,
) : ViewModel() {

    private val scope: CoroutineScope by lazy { providedScope ?: viewModelScope }

    private val _state = MutableStateFlow(ReportChartUiState())
    val state: StateFlow<ReportChartUiState> = _state.asStateFlow()

    private val trackedJobs = java.util.Collections.synchronizedList(mutableListOf<Job>())
    private var latestRequest = 0L

    private fun launchRead(block: suspend () -> Unit) {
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

    /** Load one typed result and render its PNG for the given request. */
    fun begin(family: String, year: Int, request: JSONObject, localDate: LocalDate) {
        val generation = ++latestRequest
        _state.update { it.copy(family = family, year = year, loading = true, error = null) }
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
                envelope to artifact
            }
            if (generation != latestRequest) {
                return@launchRead
            }
            outcome.fold(
                onSuccess = { (envelope, artifact) ->
                    _state.update {
                        it.copy(
                            envelope = envelope,
                            pngBytes = artifact.bytes,
                            pngSha256 = artifact.sha256,
                            loading = false,
                            error = null,
                        )
                    }
                },
                onFailure = { error ->
                    _state.update {
                        it.copy(envelope = null, pngBytes = null, pngSha256 = null, loading = false, error = error.toCoreError())
                    }
                },
            )
        }
    }

    private fun Throwable.toCoreError(): CoreError = when (this) {
        is CoreError -> this
        else -> CoreError.Unexpected(message ?: javaClass.simpleName, this)
    }

    companion object {
        fun factory(dependencies: AppDependencies): ViewModelProvider.Factory = viewModelFactory {
            initializer {
                ReportChartViewModel(
                    bridge = dependencies.bridge,
                    store = dependencies.store,
                )
            }
        }
    }
}
