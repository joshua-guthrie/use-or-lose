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
import com.westmouthbay.useorlose.core.TimeSource
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.joinAll
import kotlinx.coroutines.launch

/** The Download Holidays state (I102). */
data class HolidayDownloadUiState(
    val loading: Boolean = false,
    val error: CoreError? = null,
    val years: List<Int> = emptyList(),
    val counts: Map<Int, Int> = emptyMap(),
    val completed: Boolean = false,
) {
    val totalHolidays: Int get() = counts.values.sum()
}

/**
 * The Download Holidays setting (I102): fetches the official OPM federal
 * holiday feed through the shared bridge and publishes one holiday-cache
 * file per calendar year the CURRENT leave year covers — the leave year
 * containing today, per [TimeSource] (I116).
 */
class HolidayDownloadViewModel(
    private val maintenance: MaintenanceRead,
    private val store: StoreCoordinator,
    private val timeSource: TimeSource,
    private val providedScope: CoroutineScope? = null,
) : ViewModel() {

    private val scope: CoroutineScope by lazy { providedScope ?: viewModelScope }

    private val _state = MutableStateFlow(HolidayDownloadUiState())
    val state: StateFlow<HolidayDownloadUiState> = _state.asStateFlow()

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

    fun download() {
        _state.update { it.copy(loading = true, error = null, completed = false) }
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
            val outcome = runCatching { maintenance.downloadHolidays(snapshot, timeSource.today()) }
            if (outcome.isFailure) {
                _state.update {
                    it.copy(
                        loading = false,
                        error = outcome.exceptionOrNull()?.let { throwable ->
                            if (throwable is CoreError) throwable
                            else CoreError.Unexpected(throwable.message ?: "holiday download", throwable)
                        },
                    )
                }
                return@launchWork
            }
            val result = outcome.getOrThrow()
            val preview = result.preview
            val years = preview.optJSONArray("years")?.let { array ->
                (0 until array.length()).map { index -> array.getInt(index) }
            } ?: emptyList()
            val counts = preview.optJSONObject("counts")?.let { countsObject ->
                buildMap {
                    for (key in countsObject.keys()) {
                        put(key.toInt(), countsObject.getInt(key))
                    }
                }
            } ?: emptyMap()
            if (result.files.isEmpty()) {
                _state.update { it.copy(loading = false, completed = true, years = years, counts = counts) }
                return@launchWork
            }
            val candidate = StoreCandidate(snapshot.files)
            for ((name, text) in result.files) {
                candidate.put(name, text)
            }
            when (store.publish(candidate, expectedBase = snapshot.generationId, fingerprint = "holidays:opm")) {
                is PublishResult.Published -> _state.update {
                    it.copy(loading = false, completed = true, years = years, counts = counts)
                }
                is PublishResult.StaleBase -> _state.update {
                    it.copy(
                        loading = false,
                        error = CoreError.Read(
                            "STALE_STORE",
                            "store",
                            "The store changed while downloading. Try again.",
                        ),
                    )
                }
                is PublishResult.Rejected -> _state.update {
                    it.copy(
                        loading = false,
                        error = CoreError.Read(
                            "HOLIDAYS_REJECTED",
                            "store",
                            "The downloaded holidays could not be written to the store.",
                        ),
                    )
                }
                is PublishResult.Failed -> _state.update {
                    it.copy(
                        loading = false,
                        error = CoreError.Unexpected("Store publish failed."),
                    )
                }
            }
        }
    }

    companion object {
        fun factory(dependencies: AppDependencies): ViewModelProvider.Factory = viewModelFactory {
            initializer {
                HolidayDownloadViewModel(
                    maintenance = MaintenanceBridge(),
                    store = dependencies.store,
                    timeSource = dependencies.timeSource,
                )
            }
        }
    }
}
