package com.westmouthbay.useorlose.calendar

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CarryoverCreateRequest
import com.westmouthbay.useorlose.core.CarryoverCreationResult
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.CreationBridge
import com.westmouthbay.useorlose.core.ManualCreateRequest
import com.westmouthbay.useorlose.core.StoreFiles
import com.westmouthbay.useorlose.core.TimeSource
import com.westmouthbay.useorlose.core.TodayCreateRequest
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.joinAll
import kotlinx.coroutines.launch
import java.time.LocalDate
import java.time.ZoneId

/**
 * Owns the leave-year setup flow: method choice, the start-of-year and
 * Today balance forms, the preview, and the single confirmed publish
 * through the I04 writer. Preview and cancel write nothing; a stale base
 * or a midnight rollover forces a fresh preview and a new confirmation.
 */
class SetupViewModel(
    private val creation: com.westmouthbay.useorlose.core.CreationRead,
    private val store: StoreCoordinator,
    private val timeSource: TimeSource,
    private val timezone: String = ZoneId.systemDefault().id,
    private val providedScope: CoroutineScope? = null,
    private val opmLookup: com.westmouthbay.useorlose.core.OpmLeaveYearLookup =
        com.westmouthbay.useorlose.core.OpmLeaveYearLookupNoOp,
) : ViewModel() {

    private val scope: CoroutineScope by lazy { providedScope ?: viewModelScope }

    private val _state = MutableStateFlow(SetupUiState())
    val state: StateFlow<SetupUiState> = _state.asStateFlow()

    private val trackedJobs = java.util.Collections.synchronizedList(mutableListOf<Job>())
    private var setupRequestId = 0
    /** Superseded only by a new session or an explicit cancel (I219-REV-05). */
    private var metadataRequestId = 0

    private fun launchRead(block: suspend () -> Unit) {
        val job = scope.launch { block() }
        trackedJobs += job
        job.invokeOnCompletion { trackedJobs.remove(job) }
    }

    /** Test-only: wait for launched work to finish. */
    suspend fun awaitIdle() {
        while (true) {
            val pending = synchronized(trackedJobs) { trackedJobs.toList() }
            if (pending.isEmpty()) {
                return
            }
            pending.joinAll()
        }
    }

    /**
     * Enter the flow with the defaults load. The state resets synchronously
     * — a previous session's published flag or fields can never render or
     * act — and only the newest load may publish: a superseded or cancelled
     * load is discarded and never touches state (CORE-001). The loading
     * feedback shows while the load is in flight; a failed load leaves the
     * form unfilled for manual entry. [entryToken] binds the session to the
     * back-stack entry so the screen can refuse to render or complete any
     * state that does not belong to the entry currently on screen.
     */
    fun begin(load: suspend () -> SetupProposal, resumeDate: String?, entryToken: Any? = null) {
        setupRequestId++
        metadataRequestId++
        val requestId = setupRequestId
        // Reset before the destination renders anything a stale state could
        // act on; Back stays available through the screen's own handler.
        _state.value = SetupUiState(
            entryToken = entryToken,
            defaultsLoading = true,
            resumeDate = resumeDate,
            todayIso = timeSource.today().toString(),
        )
        launchRead {
            val proposal = try {
                load()
            } catch (cancellation: kotlinx.coroutines.CancellationException) {
                throw cancellation
            } catch (_: Throwable) {
                null
            }
            // A newer begin, an edit, or a Back/cancel supersedes this load:
            // never publish its now out-of-date defaults.
            if (requestId != setupRequestId) return@launchRead
            applyDefaults(proposal, requestId, resumeDate, entryToken)
        }
    }

    private fun applyDefaults(proposal: SetupProposal?, requestId: Int, resumeDate: String?, entryToken: Any?) {
        _state.update {
            if (proposal == null) {
                // An unavailable bridge leaves the form unfilled for manual
                // entry; the review stays blocked by the field validation.
                SetupUiState(
                    step = SetupStep.METHOD,
                    entryToken = entryToken,
                    resumeDate = resumeDate,
                    todayIso = timeSource.today().toString(),
                )
            } else {
                SetupUiState(
                    step = SetupStep.METHOD,
                    entryToken = entryToken,
                    year = proposal.year.toString(),
                    leaveYearStart = proposal.leaveYearStart,
                    payPeriods = proposal.payPeriods,
                    annualRate = accrualRateChoiceFor(proposal.annualAccrual, AccrualRateChoice.ANNUAL_CHOICES),
                    annualCustom = proposal.annualAccrual
                        .takeIf {
                            accrualRateChoiceFor(proposal.annualAccrual, AccrualRateChoice.ANNUAL_CHOICES) ==
                                AccrualRateChoice.CUSTOM
                        }
                        .orEmpty(),
                    sickRate = accrualRateChoiceFor(proposal.sickAccrual, AccrualRateChoice.SICK_CHOICES),
                    sickCustom = proposal.sickAccrual
                        .takeIf {
                            accrualRateChoiceFor(proposal.sickAccrual, AccrualRateChoice.SICK_CHOICES) ==
                                AccrualRateChoice.CUSTOM
                        }
                        .orEmpty(),
                    opmSource = if (proposal.opmDefaults) SetupOpmSource.STANDARD else SetupOpmSource.NONE,
                    resumeDate = resumeDate,
                    todayIso = timeSource.today().toString(),
                )
            }
        }
        val year = proposal?.year ?: return
        // The carryover choice is offered when the adjacent source file
        // exists; deeper schedule/policy validation happens at preview. The
        // probe is scoped to the session (metadataRequestId) and the year,
        // NOT to ordinary draft edits: a same-year edit must not drop the
        // pending choice (I219-REV-05). Only a new begin or a cancel
        // supersedes it.
        val metadataId = metadataRequestId
        launchRead {
            val opened = store.open()
            if (metadataId != metadataRequestId) return@launchRead
            val snapshot = (opened as? OpenResult.Ready)?.snapshot
            val available = snapshot?.files?.containsKey("leave_years/${year - 1}.json") == true
            _state.update {
                if (it.year == year.toString()) {
                    it.copy(
                        carryoverSourceYear = (year - 1).takeIf { available },
                    )
                } else {
                    it
                }
            }
        }
        // A fresh-store schedule starts from the standard OPM calendar; try
        // to replace it with the live OPM.gov fact sheet, whose period count
        // is computed by the shared core. Any failure is silent and leaves
        // the local defaults in place.
        if (proposal.opmDefaults) {
            launchRead {
                val fetched = runCatching { opmLookup.leaveYearScheduleFor(proposal.year) }.getOrNull()
                if (fetched == null) return@launchRead
                if (requestId != setupRequestId) return@launchRead
                val current = _state.value
                if (current.year != proposal.year.toString()) return@launchRead
                // Never overwrite a schedule the user has already edited.
                if (current.opmSource == SetupOpmSource.NONE) return@launchRead
                _state.update {
                    it.copy(
                        leaveYearStart = fetched.leaveYearStart.toString(),
                        payPeriods = fetched.payPeriodCount,
                        opmSource = SetupOpmSource.FETCHED,
                    )
                }
            }
        }
    }

    fun onYearChanged(value: String) = changeManualDraft { it.copy(year = value) }

    fun onStartChanged(value: String) = changeManualDraft { it.copy(leaveYearStart = value, opmSource = SetupOpmSource.NONE) }

    fun onPayPeriodsChanged(value: Int) = changeManualDraft { it.copy(payPeriods = value, opmSource = SetupOpmSource.NONE) }

    /**
     * The annual rate choice (I277): presets submit their exact hours; Custom
     * exposes the retained Custom text. The Custom text survives preset
     * switches (one draft), and a selection change invalidates any previous
     * preview through [changeManualDraft], exactly like an edit.
     */
    fun onAnnualRateSelected(value: AccrualRateChoice) = changeManualDraft { it.copy(annualRate = value) }

    fun onSickRateSelected(value: AccrualRateChoice) = changeManualDraft { it.copy(sickRate = value) }

    fun onAnnualCustomChanged(value: String) = changeManualDraft { it.copy(annualCustom = value) }

    fun onSickCustomChanged(value: String) = changeManualDraft { it.copy(sickCustom = value) }    fun onOpeningChanged(category: String, value: String) = changeManualDraft {
        it.copy(openings = it.openings + (category to value))
    }

    fun onTargetChanged(category: String, value: String) = changeManualDraft {
        it.copy(todayTargets = it.todayTargets + (category to value))
    }

    fun onShowOtherOpenings() = _state.update { it.copy(showOtherOpenings = !it.showOtherOpenings) }

    fun onShowOtherTargets() = _state.update { it.copy(showOtherTargets = !it.showOtherTargets) }

    fun onChooseStartOfYear() = changeManualDraft {
        it.copy(step = SetupStep.START_FORM, error = null, stale = false)
    }

    fun onChooseToday() = changeManualDraft {
        it.copy(step = SetupStep.TODAY_FORM, error = null, stale = false)
    }

    fun onBackToMethod() = changeManualDraft {
        it.copy(
            step = SetupStep.METHOD,
            preview = null,
            previewKind = null,
            carryoverPreview = null,
            carryoverPayPeriods = null,
            error = null,
            stale = false,
        )
    }

    fun onBackToForm() = changeManualDraft {
        it.copy(
            step = if (it.previewKind == SetupKind.TODAY) SetupStep.TODAY_FORM else SetupStep.START_FORM,
            preview = null,
            previewKind = null,
            error = null,
            stale = false,
        )
    }

    fun onCancel() {
        setupRequestId++
        metadataRequestId++
        val resumeDate = _state.value.resumeDate
        _state.update { SetupUiState(resumeDate = resumeDate) }
    }

    private fun changeManualDraft(change: (SetupUiState) -> SetupUiState) {
        setupRequestId++
        _state.update {
            change(it).copy(
                loading = false,
                defaultsLoading = false,
                previewedFiles = null,
                previewedBase = null,
                fieldErrors = emptyMap(),
            )
        }
    }

    /** Today is offered only when the proposed schedule contains it. */
    fun todayInRange(): Boolean {
        val state = _state.value
        val count = state.payPeriods ?: return false
        val start = runCatching { LocalDate.parse(state.leaveYearStart) }.getOrNull() ?: return false
        val end = start.plusDays((count * 14L) - 1)
        return !timeSource.today().isBefore(start) && !timeSource.today().isAfter(end)
    }

    fun onChooseCarryover() {
        val state = _state.value
        if (state.loading) return
        val year = state.year.toIntOrNull() ?: return
        reviewCarryover(year, state.carryoverSourceYear ?: year - 1, state.carryoverPayPeriods)
    }

    fun onCarryoverPayPeriodsChanged(value: Int) {
        val state = _state.value
        val year = state.year.toIntOrNull() ?: return
        val sourceYear = state.carryoverSourceYear ?: return
        if (state.step != SetupStep.CARRYOVER_REVIEW) return
        reviewCarryover(year, sourceYear, value)
    }

    fun onCarryoverBack() {
        if (_state.value.resumeDate == null) onBackToMethod() else onCancel()
    }

    fun onCarryoverConfirm() {
        val state = _state.value
        val year = state.year.toIntOrNull() ?: return
        val sourceYear = state.carryoverSourceYear ?: return
        if (state.step != SetupStep.CARRYOVER_REVIEW || state.previewedFiles == null || state.loading || state.published) {
            return
        }
        reviewCarryover(year, sourceYear, state.carryoverPayPeriods, reviewed = state)
    }

    private fun reviewCarryover(
        year: Int,
        sourceYear: Int,
        payPeriods: Int?,
        reviewed: SetupUiState? = null,
        stale: Boolean = false,
    ) {
        val requestId = ++setupRequestId
        _state.update {
            it.copy(loading = true, carryoverPayPeriods = payPeriods, error = null, carryoverBlocked = null)
        }
        launchRead {
            val snapshot = (store.open() as? OpenResult.Ready)?.snapshot
            if (requestId != setupRequestId) return@launchRead
            if (snapshot == null) {
                stopReview(unavailableStore())
                return@launchRead
            }
            if (snapshot.files.containsKey(StorePaths.yearFile(year))) {
                stopReview(destinationExists(year))
                return@launchRead
            }

            val result = runCatching {
                creation.previewCarryover(
                    CarryoverCreateRequest(
                        year = year,
                        sourceYear = sourceYear,
                        store = StoreFiles(snapshot.files),
                        payPeriods = payPeriods,
                    ),
                )
            }
            if (requestId != setupRequestId) return@launchRead
            val carryover = result.getOrElse { error ->
                _state.update {
                    it.copy(
                        step = SetupStep.METHOD,
                        loading = false,
                        previewedFiles = null,
                        previewedBase = null,
                        carryoverBlocked = error.toCoreError().describe(),
                    )
                }
                return@launchRead
            }

            if (reviewed == null ||
                reviewed.previewedBase != snapshot.generationId ||
                reviewed.carryoverPreview?.previewFingerprint != carryover.preview.previewFingerprint
            ) {
                presentCarryoverReview(carryover, snapshot.generationId, sourceYear, stale || reviewed != null)
                return@launchRead
            }

            val candidate = StoreCandidate(snapshot.files)
            carryover.files.forEach { (name, text) -> candidate.put(name, text) }
            val published = store.publish(candidate, expectedBase = snapshot.generationId, fingerprint = "carryover:$year")
            if (requestId != setupRequestId) return@launchRead
            when (published) {
                is PublishResult.Published -> _state.update {
                    it.copy(loading = false, published = true, error = null, stale = false)
                }
                PublishResult.StaleBase -> reviewCarryover(year, sourceYear, payPeriods, stale = true)
                is PublishResult.Rejected -> stopReview(
                    CoreError.Read("REJECTED", "store", published.issues.joinToString("; ") { it.message }),
                )
                is PublishResult.Failed -> _state.update {
                    it.copy(
                        loading = false,
                        error = CoreError.Unexpected("Store publish failed: ${published.reason}"),
                    )
                }
            }
        }
    }

    private fun presentCarryoverReview(
        carryover: CarryoverCreationResult,
        generationId: String,
        sourceYear: Int,
        stale: Boolean,
    ) = _state.update {
        it.copy(
            step = SetupStep.CARRYOVER_REVIEW,
            carryoverPreview = carryover.preview,
            carryoverSourceYear = sourceYear,
            previewedFiles = carryover.files,
            previewKind = SetupKind.CARRYOVER,
            previewedBase = generationId,
            loading = false,
            stale = stale,
            error = null,
        )
    }

    fun onPreview() {
        val state = _state.value
        val kind = when (state.step) {
            SetupStep.START_FORM -> SetupKind.MANUAL
            SetupStep.TODAY_FORM -> SetupKind.TODAY
            SetupStep.REVIEW -> state.previewKind ?: return
            else -> return
        }
        if (state.loading || state.published || kind == SetupKind.CARRYOVER) return

        val year = state.year.toIntOrNull()
        val start = runCatching { LocalDate.parse(state.leaveYearStart) }.getOrNull()
        val (annual, annualRateError) = rateFromSelection(state.annualRate, state.annualCustom)
        val (sick, sickRateError) = rateFromSelection(state.sickRate, state.sickCustom)
        val payPeriods = state.payPeriods
        if (year == null) {
            stopReview(CoreError.Read("INVALID_REQUEST", "year", "Enter a valid leave year."))
            return
        }
        val parsedHours = hoursWithInvalid(
            if (kind == SetupKind.TODAY) state.todayTargets else state.openings,
        )
        if (start == null || annual == null || sick == null || payPeriods == null || parsedHours.invalid.isNotEmpty()) {
            val fieldErrors = buildMap {
                if (start == null) put("start", "Choose the first pay period start date.")
                if (payPeriods == null) put("payPeriods", "Choose 26 or 27 pay periods.")
                if (annual == null) put("annual", annualRateError ?: SetupRateErrors.CHOOSE_ANNUAL)
                if (sick == null) put("sick", sickRateError ?: SetupRateErrors.CHOOSE_SICK)
                parsedHours.invalid.forEach { put("hours:$it", "Enter valid nonnegative hours.") }
            }
            stopReview(
                CoreError.Read("INVALID_REQUEST", "request", "Fix the highlighted fields to continue."),
                fieldErrors,
            )
            return
        }
        val hours = parsedHours.hours

        val today = timeSource.today()
        val requestId = ++setupRequestId
        _state.update { it.copy(loading = true, error = null, previewedFiles = null, previewedBase = null) }
        launchRead {
            val opened = store.open()
            if (requestId != setupRequestId) return@launchRead
            if (opened is OpenResult.Recoverable) {
                stopReview(unavailableStore())
                return@launchRead
            }
            val snapshot = (opened as? OpenResult.Ready)?.snapshot
            if (snapshot?.files?.containsKey(StorePaths.yearFile(year)) == true) {
                stopReview(destinationExists(year))
                return@launchRead
            }

            val config = snapshot?.files?.get(StorePaths.CONFIG)
            val result = runCatching {
                if (kind == SetupKind.TODAY) {
                    creation.previewToday(
                        TodayCreateRequest(
                            year = year,
                            leaveYearStart = start,
                            payPeriods = payPeriods,
                            annualAccrual = annual,
                            sickAccrual = sick,
                            today = today,
                            targets = hours,
                            configJson = config,
                            timezone = timezone,
                        ),
                    )
                } else {
                    creation.previewManual(
                        ManualCreateRequest(
                            year = year,
                            leaveYearStart = start,
                            payPeriods = payPeriods,
                            annualAccrual = annual,
                            sickAccrual = sick,
                            balances = hours,
                            configJson = config,
                            timezone = timezone,
                        ),
                    )
                }
            }
            if (requestId != setupRequestId) return@launchRead
            result.fold(
                onSuccess = { review ->
                    _state.update {
                        it.copy(
                            step = SetupStep.REVIEW,
                            preview = review.preview,
                            previewedFiles = review.files,
                            previewKind = kind,
                            previewedToday = today.toString(),
                            previewedBase = snapshot?.generationId,
                            todayIso = today.toString(),
                            loading = false,
                            error = null,
                            fieldErrors = emptyMap(),
                        )
                    }
                },
                onFailure = { error -> stopReview(error.toCoreError()) },
            )
        }
    }

    fun onConfirm() {
        val state = _state.value
        val files = state.previewedFiles ?: return
        val year = state.year.toIntOrNull() ?: return
        if (state.step != SetupStep.REVIEW || state.loading || state.published) return

        val requestId = ++setupRequestId
        _state.update { it.copy(loading = true, error = null) }
        launchRead {
            val opened = store.open()
            if (requestId != setupRequestId) return@launchRead
            if (opened is OpenResult.Recoverable) {
                stopReview(unavailableStore())
                return@launchRead
            }
            val snapshot = (opened as? OpenResult.Ready)?.snapshot
            if (snapshot?.files?.containsKey(StorePaths.yearFile(year)) == true) {
                stopReview(destinationExists(year))
                return@launchRead
            }
            if (snapshot?.generationId != state.previewedBase || state.previewedToday != timeSource.today().toString()) {
                refreshManualReview()
                return@launchRead
            }

            val candidate = StoreCandidate(snapshot?.files.orEmpty())
            files.forEach { (name, text) -> candidate.put(name, text) }
            val result = store.publish(candidate, expectedBase = state.previewedBase, fingerprint = "setup:$year")
            if (requestId != setupRequestId) return@launchRead
            when (result) {
                is PublishResult.Published -> _state.update {
                    it.copy(loading = false, published = true, error = null, stale = false)
                }
                PublishResult.StaleBase -> refreshManualReview()
                is PublishResult.Rejected -> stopReview(
                    CoreError.Read("REJECTED", "store", result.issues.joinToString("; ") { it.message }),
                )
                is PublishResult.Failed -> _state.update {
                    it.copy(
                        loading = false,
                        error = CoreError.Unexpected("Store publish failed: ${result.reason}"),
                    )
                }
            }
        }
    }

    private fun refreshManualReview() {
        _state.update { it.copy(loading = false, stale = true) }
        onPreview()
    }

    private fun stopReview(error: CoreError, fieldErrors: Map<String, String> = emptyMap()) {
        _state.update {
            it.copy(
                loading = false,
                previewedFiles = null,
                previewedBase = null,
                error = error,
                fieldErrors = fieldErrors,
            )
        }
    }

    private fun unavailableStore() =
        CoreError.Read("STORE_UNAVAILABLE", "store", "The existing data needs review before a new year can be created.")

    private fun destinationExists(year: Int) =
        CoreError.Read("DESTINATION_EXISTS", "year", "The $year leave year already exists.")

    /** Parsed hours with the keys that failed to parse, for field highlighting. */
    private data class HoursParse(val hours: Map<String, Double>, val invalid: Set<String>)

    /**
     * The rate a selection submits, or null with the field's error message.
     * Presets submit their exact hours and ignore the hidden Custom text;
     * an unselected rate yields (null, null) so the caller names the field,
     * and a Custom value that is blank, malformed, negative or nonfinite is
     * refused before the bridge (I277).
     */
    private fun rateFromSelection(choice: AccrualRateChoice?, custom: String): Pair<Double?, String?> {
        if (choice == null) {
            return null to null
        }
        val preset = choice.presetHours
        if (preset != null) {
            return preset to null
        }
        val trimmed = custom.trim()
        if (trimmed.isEmpty()) {
            return null to SetupRateErrors.INVALID
        }
        val value = trimmed.toDoubleOrNull()
        if (value == null || !value.isFinite() || value < 0) {
            return null to SetupRateErrors.INVALID
        }
        return value to null
    }

    private fun hoursWithInvalid(values: Map<String, String>): HoursParse {
        val result = mutableMapOf<String, Double>()
        val invalid = mutableSetOf<String>()
        for ((category, text) in values) {
            val trimmed = text.trim()
            if (trimmed.isEmpty()) {
                continue
            }
            val hours = trimmed.toDoubleOrNull()
            if (hours == null || !hours.isFinite()) {
                invalid += category
            } else {
                result[category] = hours
            }
        }
        return HoursParse(result, invalid)
    }

    private fun Throwable.toCoreError(): CoreError = when (this) {
        is CoreError -> this
        else -> CoreError.Unexpected(message ?: javaClass.simpleName, this)
    }

    private fun CoreError.describe(): String = when (this) {
        is CoreError.Read -> message
        else -> message ?: javaClass.simpleName
    }

    companion object {
        fun factory(dependencies: AppDependencies): ViewModelProvider.Factory = viewModelFactory {
            initializer {
                val creation = CreationBridge()
                SetupViewModel(
                    creation = creation,
                    store = dependencies.store,
                    timeSource = dependencies.timeSource,
                    opmLookup = { creation.publishedSchedule(it) },
                )
            }
        }
    }
}
