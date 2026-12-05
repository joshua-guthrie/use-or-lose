package com.westmouthbay.useorlose.calendar

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.westmouthbay.useorlose.core.AccountingSettingsRead
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.MaintenanceBridge
import com.westmouthbay.useorlose.core.StoreFiles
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
import org.json.JSONArray
import org.json.JSONObject
import java.time.LocalDate

enum class PreferencesStep {
    FORM,
    REVIEW,
}

/** One editable field with its effective value and origin (6B). */
data class SettingsFieldRow(
    val path: String,
    /** JSONObject.NULL represents explicit null; any JSON scalar otherwise. */
    val value: Any?,
    val origin: String,
)

/** One reviewed change row from the shared planner (6B). */
data class SettingsReviewRow(
    val field: String,
    val op: String,
    val before: Any?,
    val beforeOrigin: String,
    val after: Any?,
    val afterOrigin: String,
)

/** The accounting-preferences state (I12, T-PREF-RULE-01, 6B). */
data class PreferencesUiState(
    val step: PreferencesStep = PreferencesStep.FORM,
    /** The base view loaded from the verified store. */
    val fields: Map<String, SettingsFieldRow> = emptyMap(),
    /** The resulting view returned by the preview. */
    val previewedFields: Map<String, SettingsFieldRow> = emptyMap(),
    val review: List<SettingsReviewRow> = emptyList(),
    /** Dirty intents keyed by dotted field path: {"op": ..., "value": ...}. */
    val draft: Map<String, JSONObject> = emptyMap(),
    val previewedConfig: Map<String, String>? = null,
    val previewedBase: String? = null,
    val loading: Boolean = false,
    val error: CoreError? = null,
    val published: Boolean = false,
    val stale: Boolean = false,
)

/**
 * The accounting-preferences editor (6B): renders the shared settings view,
 * collects explicit dirty intents per field, and previews the change through
 * the shared planner before a single config-only publish. Display and
 * reminder preferences live in their own store and never enter this review.
 */
class PreferencesViewModel(
    private val maintenance: AccountingSettingsRead,
    private val store: StoreCoordinator,
    private val timeSource: TimeSource,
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

    private suspend fun readySnapshot() = (store.open() as? OpenResult.Ready)?.snapshot

    /** Load the shared settings view for the verified store. */
    fun begin() {
        _state.update {
            it.copy(
                step = PreferencesStep.FORM,
                published = false,
                error = null,
                stale = false,
                previewedConfig = null,
                previewedBase = null,
                review = emptyList(),
                previewedFields = emptyMap(),
            )
        }
        refreshFields()
    }

    /** Reload the saved values with their effective origins; keeps [PreferencesUiState.published]. */
    private fun refreshFields() {
        launchRead {
            val snapshot = readySnapshot()
            if (snapshot == null) {
                _state.update {
                    it.copy(
                        loading = false,
                        error = CoreError.Read("STORE_UNAVAILABLE", "store", "The store cannot be read."),
                    )
                }
                return@launchRead
            }
            val result = runCatching { maintenance.settingsView(StoreFiles(snapshot.files)) }
            result.fold(
                onSuccess = { view ->
                    _state.update {
                        it.copy(
                            loading = false,
                            fields = parseFields(view.preview),
                            error = null,
                        )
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

    /** A text intent: the value is only submitted when it parses for the field. */
    fun onSetText(path: String, text: String) {
        if (path !in _state.value.fields) return
        _state.update {
            it.copy(draft = it.draft + (path to JSONObject().put("op", "set").put("text", text)), error = null, stale = false)
        }
    }

    fun onSetFlag(path: String, enabled: Boolean) {
        if (path !in _state.value.fields) return
        _state.update {
            it.copy(draft = it.draft + (path to JSONObject().put("op", "set").put("value", enabled)), error = null, stale = false)
        }
    }

    fun onSetWorkdays(path: String, workdays: List<String>) {
        if (path !in _state.value.fields) return
        val array = JSONArray()
        workdays.forEach { array.put(it) }
        _state.update {
            it.copy(draft = it.draft + (path to JSONObject().put("op", "set").put("value", array)), error = null, stale = false)
        }
    }

    fun onUseDefault(path: String) {
        if (path !in _state.value.fields) return
        _state.update {
            it.copy(draft = it.draft + (path to JSONObject().put("op", "use_default")), error = null, stale = false)
        }
    }

    fun onNoCap(path: String) {
        if (path !in _state.value.fields) return
        _state.update {
            it.copy(draft = it.draft + (path to JSONObject().put("op", "no_cap")), error = null, stale = false)
        }
    }

    /** Revert a touched field back to untouched. */
    fun onClearDraft(path: String) {
        _state.update { it.copy(draft = it.draft - path, error = null, stale = false) }
    }

    /** Convert the dirty text intents into the wire change map. */
    private fun wireChanges(draft: Map<String, JSONObject>): Result<JSONObject> {
        val changes = JSONObject()
        for ((path, intent) in draft) {
            when (intent.optString("op")) {
                "set" -> {
                    if (intent.has("text")) {
                        val text = intent.getString("text")
                        val kind = textFieldKind(path)
                        val value: Any? = when (kind) {
                            TextFieldKind.HOURS -> text.trim().toDoubleOrNull()?.takeIf { it.isFinite() }
                            TextFieldKind.CLOCK -> text.trim().takeIf { it.isNotEmpty() }
                            TextFieldKind.DATE -> text.trim().takeIf { it.isNotEmpty() }
                        }
                        if (value == null) {
                            return Result.failure(
                                when (kind) {
                                    TextFieldKind.HOURS -> CoreError.Read(
                                        "SETTINGS_INVALID_HOURS",
                                        path,
                                        "Enter finite hours of zero or more.",
                                    )
                                    TextFieldKind.CLOCK -> CoreError.Read(
                                        "SETTINGS_INVALID_TOUR",
                                        path,
                                        "Enter a time in 24-hour HH:MM format.",
                                    )
                                    TextFieldKind.DATE -> CoreError.Read(
                                        "SETTINGS_INVALID_HISTORY_START",
                                        path,
                                        "Enter a verified start date in YYYY-MM-DD format, no later than today.",
                                    )
                                },
                            )
                        }
                        changes.put(path, JSONObject().put("op", "set").put("value", value))
                    } else {
                        changes.put(path, JSONObject().put("op", "set").put("value", intent.get("value")))
                    }
                }
                "use_default" -> changes.put(path, JSONObject().put("op", "use_default"))
                "no_cap" -> changes.put(path, JSONObject().put("op", "no_cap"))
            }
        }
        return Result.success(changes)
    }

    fun onPreview() {
        val state = _state.value
        if (state.draft.isEmpty()) {
            _state.update { it.copy(error = CoreError.Read("SETTINGS_INVALID_ACTION", "changes", "Choose a change to review.")) }
            return
        }
        _state.update { it.copy(loading = true, error = null, stale = false) }
        launchRead {
            val snapshot = readySnapshot()
            if (snapshot == null) {
                _state.update {
                    it.copy(
                        loading = false,
                        error = CoreError.Read("STORE_UNAVAILABLE", "store", "The store cannot be read."),
                    )
                }
                return@launchRead
            }
            val changes = wireChanges(state.draft)
            val failure = changes.exceptionOrNull()
            if (failure != null) {
                _state.update { it.copy(loading = false, error = failure as? CoreError ?: CoreError.Unexpected(failure.message ?: "Invalid change.", failure)) }
                return@launchRead
            }
            val result = runCatching {
                maintenance.previewSettings(StoreFiles(snapshot.files), changes.getOrThrow(), timeSource.today())
            }
            result.fold(
                onSuccess = { preview ->
                    _state.update {
                        it.copy(
                            loading = false,
                            step = PreferencesStep.REVIEW,
                            previewedFields = parseFields(preview.preview),
                            review = parseReview(preview.preview),
                            previewedConfig = preview.files,
                            previewedBase = snapshot.generationId,
                            error = null,
                        )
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

    fun onConfirm() {
        val state = _state.value
        val files = state.previewedConfig ?: return
        val base = state.previewedBase ?: return
        if (state.published) return
        _state.update { it.copy(loading = true, error = null) }
        launchRead {
            val snapshot = readySnapshot()
            if (snapshot == null) {
                _state.update {
                    it.copy(
                        loading = false,
                        error = CoreError.Read("STORE_UNAVAILABLE", "store", "The store cannot be read."),
                    )
                }
                return@launchRead
            }
            if (files.isEmpty()) {
                // A true no-op: nothing to publish; reload the saved view.
                _state.update {
                    it.copy(
                        loading = false,
                        step = PreferencesStep.FORM,
                        review = emptyList(),
                        previewedFields = emptyMap(),
                        previewedConfig = null,
                        previewedBase = null,
                        error = null,
                    )
                }
                refreshFields()
                return@launchRead
            }
            val candidate = StoreCandidate()
            snapshot.files.forEach { (name, text) -> candidate.put(name, text) }
            for ((name, text) in files) {
                candidate.put(name, text)
            }
            val published = store.publish(
                candidate,
                expectedBase = base,
                fingerprint = "preferences",
            )
            when (published) {
                is PublishResult.Published -> {
                    _state.update {
                        it.copy(
                            loading = false,
                            published = true,
                            error = null,
                            stale = false,
                            step = PreferencesStep.FORM,
                            review = emptyList(),
                            previewedFields = emptyMap(),
                            previewedConfig = null,
                            previewedBase = null,
                        )
                    }
                    // Reload the saved values with their effective origins.
                    refreshFields()
                }
                PublishResult.StaleBase -> _state.update {
                    it.copy(
                        loading = false,
                        stale = true,
                        step = PreferencesStep.FORM,
                        review = emptyList(),
                        previewedFields = emptyMap(),
                        previewedConfig = null,
                        previewedBase = null,
                    )
                }
                is PublishResult.Rejected -> _state.update {
                    it.copy(
                        loading = false,
                        error = CoreError.Read(
                            "REJECTED",
                            "store",
                            published.issues.joinToString("; ") { it.message },
                        ),
                    )
                }
                is PublishResult.Failed -> _state.update {
                    it.copy(
                        loading = false,
                        error = CoreError.Unexpected("Store publish failed: ${published.reason}"),
                    )
                }
            }
        }
    }

    fun onBackToDraft() {
        _state.update {
            it.copy(
                step = PreferencesStep.FORM,
                review = emptyList(),
                previewedFields = emptyMap(),
                previewedConfig = null,
                previewedBase = null,
                error = null,
                stale = false,
            )
        }
    }

    /** The current effective value/origin for a field, honoring draft intent. */
    fun effective(field: SettingsFieldRow): SettingsFieldRow {
        val intent = _state.value.draft[field.path] ?: return field
        return when (intent.optString("op")) {
            "use_default" -> field.copy(origin = "default")
            "no_cap" -> field.copy(value = JSONObject.NULL, origin = "override")
            else -> field
        }
    }

    private fun parseFields(preview: JSONObject): Map<String, SettingsFieldRow> {
        val fieldsObject = preview.optJSONObject("fields") ?: return emptyMap()
        val rows = mutableMapOf<String, SettingsFieldRow>()
        for (path in fieldsObject.keys()) {
            val entry = fieldsObject.getJSONObject(path)
            rows[path] = SettingsFieldRow(
                path = path,
                value = entry.opt("value") ?: JSONObject.NULL,
                origin = entry.optString("origin", "default"),
            )
        }
        return rows
    }

    private fun parseReview(preview: JSONObject): List<SettingsReviewRow> {
        val array = preview.optJSONArray("review") ?: return emptyList()
        return (0 until array.length()).map { index ->
            val row = array.getJSONObject(index)
            val before = row.optJSONObject("before")
            val after = row.optJSONObject("after")
            SettingsReviewRow(
                field = row.getString("field"),
                op = row.getString("op"),
                before = before?.opt("value") ?: JSONObject.NULL,
                beforeOrigin = before?.optString("origin", "default") ?: "default",
                after = after?.opt("value") ?: JSONObject.NULL,
                afterOrigin = after?.optString("origin", "default") ?: "default",
            )
        }
    }

    companion object {
        fun factory(dependencies: AppDependencies): ViewModelProvider.Factory = viewModelFactory {
            initializer {
                PreferencesViewModel(
                    maintenance = MaintenanceBridge(),
                    store = dependencies.store,
                    timeSource = dependencies.timeSource,
                )
            }
        }
    }
}

/** The wire kinds for text draft intents. */
enum class TextFieldKind {
    HOURS,
    CLOCK,
    DATE,
}

private val CAP_FIELDS = setOf(
    "rules.annual.carryover_limit_hours",
    "rules.sick.carryover_limit_hours",
    "rules.credit.max_carryover_hours",
    "defaults.time_increment_hours",
    "defaults.annual_leave_accrual_hours",
    "defaults.sick_leave_accrual_hours",
)

private val CLOCK_FIELDS = setOf(
    "defaults.workday_start",
    "defaults.workday_end",
    "defaults.lunch_start",
    "defaults.lunch_end",
)

private val DATE_FIELDS = setOf("rules.fmla.history_complete_from")

private fun textFieldKind(path: String): TextFieldKind = when (path) {
    in CAP_FIELDS -> TextFieldKind.HOURS
    in CLOCK_FIELDS -> TextFieldKind.CLOCK
    in DATE_FIELDS -> TextFieldKind.DATE
    else -> TextFieldKind.HOURS
}
