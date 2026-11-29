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
import com.westmouthbay.useorlose.core.StoreFiles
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
import org.json.JSONObject

/** The accounting-preferences state (I12, T-PREF-RULE-01). */
data class PreferencesUiState(
    val annualCap: String = "",
    val sickCap: String = "",
    val creditCap: String = "",
    val loading: Boolean = false,
    val error: CoreError? = null,
    val published: Boolean = false,
    val stale: Boolean = false,
)

/**
 * The accounting-preferences editor: the carryover caps, validated through
 * the shared config and published once through the store.
 */
class PreferencesViewModel(
    private val maintenance: MaintenanceRead,
    private val store: StoreCoordinator,
    private val providedScope: CoroutineScope? = null,
) : ViewModel() {

    private val scope: CoroutineScope by lazy { providedScope ?: viewModelScope }

    private val _state = MutableStateFlow(PreferencesUiState())
    val state: StateFlow<PreferencesUiState> = _state.asStateFlow()

    private val trackedJobs = java.util.Collections.synchronizedList(mutableListOf<Job>())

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

    fun begin() {
        _state.update { it.copy(published = false, error = null, stale = false) }
        launchRead {
            val snapshot = (store.open() as? OpenResult.Ready)?.snapshot ?: return@launchRead
            val config = snapshot.files["config.json"]
            val parsed = runCatching { JSONObject(config ?: "{}") }.getOrNull()
            val rules = parsed?.optJSONObject("rules") ?: JSONObject()
            fun cap(category: String, key: String): String {
                val value = rules.optJSONObject(category)?.opt(key)
                return when (value) {
                    null, JSONObject.NULL -> ""
                    else -> value.toString()
                }
            }
            _state.update {
                it.copy(
                    annualCap = cap("annual", "carryover_limit_hours"),
                    sickCap = cap("sick", "carryover_limit_hours"),
                    creditCap = cap("credit", "max_carryover_hours"),
                )
            }
        }
    }

    fun onAnnualCapChanged(value: String) = _state.update { it.copy(annualCap = value) }

    fun onSickCapChanged(value: String) = _state.update { it.copy(sickCap = value) }

    fun onCreditCapChanged(value: String) = _state.update { it.copy(creditCap = value) }

    fun save() {
        _state.update { it.copy(loading = true, error = null) }
        launchRead {
            val snapshot = (store.open() as? OpenResult.Ready)?.snapshot
            if (snapshot == null) {
                _state.update {
                    it.copy(
                        loading = false,
                        error = CoreError.Read("STORE_UNAVAILABLE", "store", "The store cannot be read."),
                    )
                }
                return@launchRead
            }
            val config = snapshot.files["config.json"] ?: "{}"
            val rules = mutableMapOf<String, Map<String, Any>>()
            fun putCap(category: String, key: String, value: String) {
                val number = value.trim().toDoubleOrNull()
                if (value.isNotBlank()) {
                    if (number == null || !number.isFinite()) {
                        throw CoreError.Read("INVALID_HOURS", "hours", "Enter a valid number.")
                    }
                    rules[category] = (rules[category] ?: emptyMap()) + (key to number)
                }
            }
            val result = runCatching {
                putCap("annual", "carryover_limit_hours", _state.value.annualCap)
                putCap("sick", "carryover_limit_hours", _state.value.sickCap)
                putCap("credit", "max_carryover_hours", _state.value.creditCap)
                maintenance.setRules(StoreFiles(snapshot.files), config, rules)
            }
            result.fold(
                onSuccess = { maintenanceResult ->
                    val candidate = StoreCandidate()
                    snapshot.files.forEach { (name, text) -> candidate.put(name, text) }
                    for ((name, text) in maintenanceResult.files) {
                        candidate.put(name, text)
                    }
                    val publishOutcome = store.publish(
                        candidate,
                        expectedBase = snapshot.generationId,
                        fingerprint = "preferences",
                    )
                    when (publishOutcome) {
                        is PublishResult.Published -> _state.update {
                            it.copy(loading = false, published = true, error = null, stale = false)
                        }
                        PublishResult.StaleBase -> _state.update { it.copy(loading = false, stale = true) }
                        is PublishResult.Rejected -> _state.update {
                            it.copy(
                                loading = false,
                                error = CoreError.Read(
                                    "REJECTED",
                                    "store",
                                    publishOutcome.issues.joinToString("; ") { it.message },
                                ),
                            )
                        }
                        is PublishResult.Failed -> _state.update {
                            it.copy(
                                loading = false,
                                error = CoreError.Unexpected("Store publish failed: ${publishOutcome.reason}"),
                            )
                        }
                    }
                },
                onFailure = { error ->
                    _state.update {
                        it.copy(loading = false, error = (error as? CoreError) ?: CoreError.Unexpected(error.message ?: error.javaClass.simpleName, error))
                    }
                },
            )
        }
    }

    companion object {
        fun factory(dependencies: AppDependencies): ViewModelProvider.Factory = viewModelFactory {
            initializer {
                PreferencesViewModel(
                    maintenance = MaintenanceBridge(),
                    store = dependencies.store,
                )
            }
        }
    }
}
