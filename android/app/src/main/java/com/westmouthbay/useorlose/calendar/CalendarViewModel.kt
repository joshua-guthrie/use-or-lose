package com.westmouthbay.useorlose.calendar

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CarryoverStatusRow
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.CreationBridge
import com.westmouthbay.useorlose.core.CreationRead
import com.westmouthbay.useorlose.core.MaintenanceBridge
import com.westmouthbay.useorlose.core.MaintenanceRead
import com.westmouthbay.useorlose.core.SetupDefaultsRequest
import com.westmouthbay.useorlose.core.StoreFiles
import com.westmouthbay.useorlose.core.CoreRead
import com.westmouthbay.useorlose.core.DatedBalanceRequest
import com.westmouthbay.useorlose.core.DateRequest
import com.westmouthbay.useorlose.core.MonthViewRequest
import com.westmouthbay.useorlose.core.TimeSource
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StorageSnapshot
import com.westmouthbay.useorlose.storage.StoreCoordinator
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.joinAll
import kotlinx.coroutines.launch
import java.io.IOException
import java.time.LocalDate
import java.time.YearMonth

/**
 * Owns the Calendar state across rotation and route return. Reads are
 * launch-and-forget coroutines matched back to the latest request identity;
 * a stale month or balance response can never replace a newer result.
 *
 * In tests, construct with an external scope (e.g. `Unconfined`) and call
 * [awaitIdle] before asserting. In production the injected scope is null and
 * the view model's own scope is used; [awaitIdle] is test-only plumbing.
 */
class CalendarViewModel(
    private val bridge: CoreRead,
    private val creation: CreationRead,
    private val maintenance: MaintenanceRead,
    private val store: StoreCoordinator,
    private val timeSource: TimeSource,
    val displaySettings: CalendarDisplaySettings,
    private val application: android.content.Context? = null,
    private val providedScope: CoroutineScope? = null,
) : ViewModel() {

    private val scope: CoroutineScope by lazy { providedScope ?: viewModelScope }

    private val _state = MutableStateFlow(
        CalendarUiState(displaySettings = displaySettings),
    )
    val state: StateFlow<CalendarUiState> = _state.asStateFlow()

    /** Jobs launched by [launchRead]; appended on the action thread and drained by [awaitIdle]. */
    private val trackedJobs = java.util.Collections.synchronizedList(mutableListOf<Job>())

    private var snapshot: StorageSnapshot? = null
    private var years: Map<Int, YearMetadata> = emptyMap()
    private var started = false

    private var monthRequestId = 0
    private var balanceRequestId = 0
    private var periodRequestId = 0
    private var pickerMonthRequestId = 0

    // ---- lifecycle -------------------------------------------------------

    /** Fresh Calendar launch: open the store, then read today's month and balance. */
    fun onLaunch() {
        if (started) return
        started = true
        refreshAfterSetup()
    }

    /**
     * After leave-year setup publishes a new generation, reopen the store
     * and resume the reads (including the balance lookup that asked for the
     * missing year).
     */
    /** The editor draft preserved across a setup handoff (T-CAL-YEAR-02). */
    private var _editorDraft: EditorDraft? = null

    fun stashEditorDraft(draft: EditorDraft) {
        _editorDraft = draft
    }

    fun consumeEditorDraft(): EditorDraft? = _editorDraft.also { _editorDraft = null }

    /** The 02-02 carryover warning for the displayed linked year. */
    fun checkCarryoverStatus() {
        val year = _state.value.displayMonth?.year ?: return
        launchRead {
            val snapshot = (store.open() as? OpenResult.Ready)?.snapshot ?: return@launchRead
            val result = runCatching {
                maintenance.carryoverStatus(
                    year,
                    StoreFiles(snapshot.files),
                    snapshot.files["config.json"],
                )
            }
            result.fold(
                onSuccess = { status ->
                    val stale = status.rows.firstOrNull { it.state == "stale" }
                    _state.update { it.copy(carryoverWarning = stale) }
                },
                onFailure = { _state.update { it.copy(carryoverWarning = null) } },
            )
        }
    }

    /** Record a reviewed decline of the current source fingerprint. */
    fun acknowledgeCarryover() {
        val row = _state.value.carryoverWarning ?: return
        _state.update { it.copy(carryoverWarning = null) }
        launchRead {
            val snapshot = (store.open() as? OpenResult.Ready)?.snapshot ?: return@launchRead
            val result = runCatching {
                maintenance.acknowledgeCarryover(
                    row.year,
                    StoreFiles(snapshot.files),
                    snapshot.files["config.json"],
                )
            }
            result.fold(
                onSuccess = { maintenanceResult ->
                    val candidate = StoreCandidate()
                    snapshot.files.forEach { (name, text) -> candidate.put(name, text) }
                    for ((name, text) in maintenanceResult.files) {
                        candidate.put(name, text)
                    }
                    when (store.publish(candidate, expectedBase = snapshot.generationId, fingerprint = "ack:${row.year}")) {
                        is PublishResult.Published -> refreshAfterSetup()
                        PublishResult.StaleBase -> _state.update { it.copy(carryoverWarning = row) }
                        else -> _state.update { it.copy(carryoverWarning = row) }
                    }
                },
                onFailure = { _state.update { it.copy(carryoverWarning = row) } },
            )
        }
    }

    fun refreshAfterSetup() {
        // The setup route can return to Calendar while the new snapshot opens.
        _state.update { it.copy(setupRequired = false) }
        launchRead { presentStore(store.open()) }
    }

    fun refreshAfterRestore(verified: StorageSnapshot) {
        _state.update { it.copy(setupRequired = false) }
        launchRead { presentStore(OpenResult.Ready(verified)) }
    }

    fun retryStoreOpen() {
        val recovery = _state.value.recovery ?: return
        if (recovery.busy) return
        _state.update { it.copy(recovery = recovery.copy(busy = true, failed = false)) }
        refreshAfterSetup()
    }

    fun recoverStore(generationId: String) {
        val recovery = _state.value.recovery ?: return
        if (recovery.busy || recovery.choices.none { it.generationId == generationId }) return
        _state.update { it.copy(recovery = recovery.copy(busy = true, failed = false)) }
        launchRead {
            val result = try {
                store.recover(generationId)
            } catch (_: IOException) {
                store.open()
            }
            presentStore(result, recoveryFailed = result is OpenResult.Recoverable)
        }
    }

    private suspend fun presentStore(opened: OpenResult, recoveryFailed: Boolean = false) {
        if (opened !is OpenResult.Ready) {
            snapshot = null
            years = emptyMap()
            monthRequestId++
            balanceRequestId++
            periodRequestId++
            pickerMonthRequestId++
            val recovery = (opened as? OpenResult.Recoverable)?.let {
                StoreRecoveryUiState(it.choices, failed = recoveryFailed)
            }
            val unavailable = CoreError.Unexpected("Store did not open: ${opened.javaClass.simpleName}.")
            _state.update {
                CalendarUiState(
                    displaySettings = it.displaySettings,
                    storeOpening = false,
                    setupRequired = opened is OpenResult.Empty,
                    recovery = recovery,
                    monthError = unavailable,
                    balanceError = unavailable,
                )
            }
            return
        }

        snapshot = opened.snapshot
        years = parseYearMetadata(opened.snapshot)
        val today = timeSource.today()
        _state.update {
            it.copy(
                today = it.today ?: today,
                displayMonth = it.displayMonth ?: YearMonth.from(today),
                balanceDate = it.balanceDate ?: today,
                storeOpening = false,
                setupRequired = false,
                openedAfterRecovery = it.openedAfterRecovery || it.recovery != null,
                recovery = null,
            )
        }
        loadMonth(_state.value.displayMonth ?: YearMonth.from(today))
        loadBalance(_state.value.balanceDate ?: today)
    }

    /** The injected clock's current local date (the `TimeSource` seam). */
    fun today(): LocalDate = timeSource.today()

    /**
     * The setup proposal for an uncovered [date]: the adjacent successor of
     * the latest stored year, or the calendar year of the date plus the
     * shared core's standard OPM pay-period schedule defaults on a fresh
     * store. The defaults load through the creation bridge off the main
     * thread; an unavailable bridge leaves the form fields unfilled for
     * manual entry instead of substituting phone-side defaults.
     */
    suspend fun setupProposalFor(date: LocalDate): SetupProposal {
        val metadata = years.values.sortedByDescending { it.end }.firstOrNull()
        val config = snapshot?.files?.get("config.json")
        // A fresh store starts from the standard OPM leave-year grid; an
        // existing store resumes exactly one day after its latest year and
        // is not an OPM default. The successor date wins over the grid and
        // is never snapped.
        val successor = metadata?.end?.plusDays(1)
        val year = successor?.year ?: date.year
        val defaults = try {
            creation.setupDefaults(
                SetupDefaultsRequest(year = year, successorStart = successor, configJson = config),
            )
        } catch (cancellation: kotlinx.coroutines.CancellationException) {
            // A cancelled route must never call begin on its way out.
            throw cancellation
        } catch (_: Throwable) {
            null
        }
        val start = defaults?.leaveYearStart ?: successor
        return SetupProposal(
            year = year,
            leaveYearStart = start?.toString() ?: "",
            payPeriods = defaults?.payPeriodCount,
            // Lossless plain decimal text (I277): a saved 5.9999 must never
            // be rounded by the hour formatter into the six preset.
            annualAccrual = defaults?.annualAccrual
                ?.let { java.math.BigDecimal.valueOf(it).stripTrailingZeros().toPlainString() } ?: "",
            sickAccrual = defaults?.sickAccrual
                ?.let { java.math.BigDecimal.valueOf(it).stripTrailingZeros().toPlainString() } ?: "",
            opmDefaults = successor == null && defaults != null,
        )
    }

    /**
     * The local date advanced (clock tick or test hook). Today-following
     * refreshes the cutoff and follows the day into a new month only when the
     * previous today's month was on screen; a browsed month is preserved.
     * An explicit confirmed cutoff stays fixed when the clock changes.
     */
    fun onLocalDateAdvance(newToday: LocalDate) {
        val current = _state.value
        val newMonth = YearMonth.from(newToday)
        if (!current.followsToday) {
            _state.update { it.copy(today = newToday) }
            return
        }
        val previousTodayMonth = current.today?.let { YearMonth.from(it) }
        val wasShowingTodayMonth = current.displayMonth == previousTodayMonth
        _state.update {
            it.copy(
                today = newToday,
                balanceDate = newToday,
                displayMonth = if (wasShowingTodayMonth) newMonth else it.displayMonth,
            )
        }
        launchRead {
            if (_state.value.displayMonth == newMonth) {
                loadMonth(newMonth)
            }
            loadBalance(newToday)
        }
    }

    // ---- month and day ---------------------------------------------------

    /** Browse to another month; the balance date and result stay paired. */
    fun onSelectMonth(month: YearMonth) {
        if (_state.value.displayMonth == month) {
            return
        }
        _state.update { it.copy(displayMonth = month) }
        launchRead { loadMonth(month) }
    }

    /** Open the read-only day route for [date]; the cutoff is untouched. */
    fun onOpenDay(date: LocalDate) {
        _state.update { it.copy(selectedDay = date) }
    }

    fun onCloseDay() {
        _state.update { it.copy(selectedDay = null) }
    }

    // ---- balance picker --------------------------------------------------

    /** Open the picker with the draft initialized to the committed cutoff. */
    fun onChooseDate() {
        val anchor = _state.value.balanceDate ?: return
        _state.update {
            it.copy(
                pickerDraft = anchor,
                pickerMonth = YearMonth.from(anchor),
                pickerAnchor = anchor,
            )
        }
        launchRead { loadPickerMonth(YearMonth.from(anchor)) }
    }

    /** Choosing a cell updates the pending draft only. */
    fun onPickerDaySelected(date: LocalDate) {
        _state.update { it.copy(pickerDraft = date) }
    }

    /** A shortcut updates the draft and moves the picker month to it. */
    fun onPickerShortcutSelected(date: LocalDate) {
        val month = YearMonth.from(date)
        _state.update {
            it.copy(
                pickerDraft = date,
                pickerMonth = month,
            )
        }
        if (_state.value.pickerMonthFor != month) {
            launchRead { loadPickerMonth(month) }
        }
    }

    /**
     * Navigating the picker to another month re-anchors the shortcuts on
     * that month's first day and loads the month's grid.
     */
    fun onPickerMonthChanged(month: YearMonth) {
        _state.update {
            it.copy(
                pickerMonth = month,
                pickerAnchor = month.atDay(1),
            )
        }
        if (_state.value.pickerMonthFor != month) {
            launchRead { loadPickerMonth(month) }
        }
    }

    /**
     * Commit the draft: leave Today following, clear the previous visible
     * result and show loading while the requested date resolves.
     */
    fun onConfirmPicker() {
        val draft = _state.value.pickerDraft ?: return
        _state.update {
            it.copy(
                balanceDate = draft,
                followsToday = false,
                pickerDraft = null,
                pickerMonth = null,
                pickerAnchor = null,
                pickerMonthFor = null,
                pickerMonthResult = null,
                pickerMonthLoading = false,
                pickerMonthError = null,
                balanceFor = null,
                balance = null,
                balanceLoading = true,
                balanceError = null,
                periodFor = null,
                period = null,
                periodLoading = false,
                periodError = null,
            )
        }
        launchRead { loadBalance(draft) }
    }

    /** Cancel discards the draft and picker month; the result stays. */
    fun onCancelPicker() {
        _state.update {
            it.copy(
                pickerDraft = null,
                pickerMonth = null,
                pickerAnchor = null,
                pickerMonthFor = null,
                pickerMonthResult = null,
                pickerMonthLoading = false,
                pickerMonthError = null,
            )
        }
    }

    // ---- menu ------------------------------------------------------------

    /** Menu > Today: restore today's month and cutoff, supersede in-flight reads. */
    fun onMenuToday() {
        val today = timeSource.today()
        val month = YearMonth.from(today)
        monthRequestId++
        balanceRequestId++
        periodRequestId++
        pickerMonthRequestId++
        _state.update {
            it.copy(
                today = today,
                displayMonth = month,
                balanceDate = today,
                followsToday = true,
                selectedDay = null,
                pickerDraft = null,
                pickerMonth = null,
                pickerAnchor = null,
            )
        }
        launchRead {
            loadMonth(month)
            loadBalance(today)
        }
    }

    // ---- retries ---------------------------------------------------------

    fun onRetryMonth() {
        val month = _state.value.displayMonth ?: return
        launchRead { loadMonth(month) }
    }

    fun onRetryBalance() {
        val date = _state.value.balanceDate ?: return
        launchRead { loadBalance(date) }
    }

    fun onRetryPeriod() {
        val date = _state.value.periodFor ?: _state.value.balanceDate ?: return
        launchRead { loadPeriod(date) }
    }

    // ---- derived presentation -------------------------------------------

    /**
     * The first two known pay-period ends on or after [anchor], ordered by
     * date, from the leave year covering the anchor. Empty when none qualify
     * (the picker then hides the shortcut group).
     */
    fun nearbyPayPeriodEnds(anchor: LocalDate): List<StoredPeriod> {
        val covering = years.values.firstOrNull { anchor in it.start..it.end } ?: return emptyList()
        return covering.periods
            .filter { it.end >= anchor }
            .sortedBy { it.end }
            .take(2)
    }

    /** The leave-year end matching [date], for the year-end marker. */
    fun leaveYearEndFor(date: LocalDate): LocalDate? =
        years.values.firstOrNull { date in it.start..it.end }?.end

    /** The leave-year number covering [date], for day events and labels. */
    fun leaveYearNumberFor(date: LocalDate): Int? =
        years.values.firstOrNull { date in it.start..it.end }?.year

    /** Stored leave years for the month picker's year row. */
    fun availableYears(): List<Int> = years.keys.sorted()

    // ---- reads -----------------------------------------------------------

    private suspend fun loadMonth(month: YearMonth) {
        val id = ++monthRequestId
        val currentSnapshot = snapshot
        if (currentSnapshot == null) {
            _state.update {
                it.copy(
                    monthLoading = false,
                    monthError = CoreError.Unexpected("No store snapshot is open."),
                )
            }
            return
        }
        val monthStart = month.atDay(1)
        val monthEnd = month.atEndOfMonth()
        val covering = years.values.firstOrNull { monthStart <= it.end && monthEnd >= it.start }
        if (covering == null) {
            _state.update {
                it.copy(
                    monthFor = null,
                    month = null,
                    monthLoading = false,
                    monthError = CoreError.Read(
                        CoreError.LEAVE_YEAR_NOT_FOUND,
                        "month",
                        "No leave year covers ${month.atDay(1)}.",
                    ),
                )
            }
            return
        }
        _state.update { it.copy(monthLoading = true, monthError = null) }
        val localDate = _state.value.today ?: timeSource.today()
        val result = runCatching {
            bridge.monthView(
                currentSnapshot,
                MonthViewRequest(
                    year = covering.year,
                    month = month.monthValue,
                    calendarYear = month.year,
                ),
                localDate,
            )
        }
        if (id != monthRequestId || _state.value.displayMonth != month) {
            return
        }
        result.fold(
            onSuccess = { view ->
                _state.update {
                    it.copy(
                        monthFor = month,
                        month = view,
                        monthLoading = false,
                        monthError = null,
                    )
                }
            },
            onFailure = { error ->
                _state.update {
                    it.copy(
                        monthFor = null,
                        month = null,
                        monthLoading = false,
                        monthError = error.toCoreError(),
                    )
                }
            },
        )
    }

    private suspend fun loadPickerMonth(month: YearMonth) {
        val id = ++pickerMonthRequestId
        val currentSnapshot = snapshot
        if (currentSnapshot == null) {
            _state.update {
                it.copy(
                    pickerMonthLoading = false,
                    pickerMonthError = CoreError.Unexpected("No store snapshot is open."),
                )
            }
            return
        }
        val monthStart = month.atDay(1)
        val monthEnd = month.atEndOfMonth()
        val covering = years.values.firstOrNull { monthStart <= it.end && monthEnd >= it.start }
        if (covering == null) {
            _state.update {
                it.copy(
                    pickerMonthFor = null,
                    pickerMonthResult = null,
                    pickerMonthLoading = false,
                    pickerMonthError = CoreError.Read(
                        CoreError.LEAVE_YEAR_NOT_FOUND,
                        "month",
                        "No leave year covers ${month.atDay(1)}.",
                    ),
                )
            }
            return
        }
        _state.update { it.copy(pickerMonthLoading = true, pickerMonthError = null) }
        val localDate = _state.value.today ?: timeSource.today()
        val result = runCatching {
            bridge.monthView(
                currentSnapshot,
                MonthViewRequest(
                    year = covering.year,
                    month = month.monthValue,
                    calendarYear = month.year,
                ),
                localDate,
            )
        }
        if (id != pickerMonthRequestId || _state.value.pickerMonth != month) {
            return
        }
        result.fold(
            onSuccess = { view ->
                _state.update {
                    it.copy(
                        pickerMonthFor = month,
                        pickerMonthResult = view,
                        pickerMonthLoading = false,
                        pickerMonthError = null,
                    )
                }
            },
            onFailure = { error ->
                _state.update {
                    it.copy(
                        pickerMonthFor = month,
                        pickerMonthResult = null,
                        pickerMonthLoading = false,
                        pickerMonthError = error.toCoreError(),
                    )
                }
            },
        )
    }

    private suspend fun loadBalance(date: LocalDate) {
        val id = ++balanceRequestId
        val currentSnapshot = snapshot
        if (currentSnapshot == null) {
            _state.update {
                it.copy(
                    balanceLoading = false,
                    balanceError = CoreError.Unexpected("No store snapshot is open."),
                )
            }
            return
        }
        _state.update { it.copy(balanceLoading = true, balanceError = null) }
        val localDate = _state.value.today ?: timeSource.today()
        val result = runCatching {
            bridge.datedBalance(currentSnapshot, DatedBalanceRequest(asOf = date), localDate)
        }
        if (id != balanceRequestId || _state.value.balanceDate != date) {
            return
        }
        result.fold(
            onSuccess = { balance ->
                _state.update {
                    it.copy(
                        balanceFor = date,
                        balance = balance,
                        balanceLoading = false,
                        balanceError = null,
                    )
                }
                val covering = years.values.firstOrNull { date in it.start..it.end }
                if (covering != null) {
                    val yearEnd = runCatching {
                        bridge.yearEndBalance(
                            currentSnapshot,
                            asOf = date,
                            year = covering.year,
                            localDate = localDate,
                        )
                    }.getOrNull()
                    _state.update { it.copy(yearEnd = yearEnd) }
                }
            },
            onFailure = { error ->
                _state.update {
                    it.copy(
                        balanceFor = date,
                        balance = null,
                        balanceLoading = false,
                        balanceError = error.toCoreError(),
                    )
                }
            },
        )
        loadPeriodIfEnd(date)
    }

    /** When the committed cutoff is a stored period end, load its detail. */
    private suspend fun loadPeriodIfEnd(date: LocalDate) {
        val covering = years.values.firstOrNull { date in it.start..it.end }
        val isEnd = covering?.periods?.any { it.end == date } == true
        if (!isEnd) {
            _state.update {
                it.copy(
                    periodFor = null,
                    period = null,
                    periodLoading = false,
                    periodError = null,
                )
            }
            return
        }
        loadPeriod(date)
    }

    private suspend fun loadPeriod(date: LocalDate) {
        val id = ++periodRequestId
        val currentSnapshot = snapshot
        if (currentSnapshot == null) {
            _state.update {
                it.copy(
                    periodLoading = false,
                    periodError = CoreError.Unexpected("No store snapshot is open."),
                )
            }
            return
        }
        _state.update { it.copy(periodLoading = true, periodError = null) }
        val localDate = _state.value.today ?: timeSource.today()
        val result = runCatching {
            bridge.payPeriod(currentSnapshot, DateRequest(date), localDate)
        }
        if (id != periodRequestId || _state.value.balanceDate != date) {
            return
        }
        result.fold(
            onSuccess = { detail ->
                _state.update {
                    it.copy(
                        periodFor = date,
                        period = detail,
                        periodLoading = false,
                        periodError = null,
                    )
                }
            },
            onFailure = { error ->
                _state.update {
                    it.copy(
                        periodFor = date,
                        period = null,
                        periodLoading = false,
                        periodError = error.toCoreError(),
                    )
                }
            },
        )
    }

    // ---- plumbing --------------------------------------------------------

    private fun launchRead(block: suspend () -> Unit) {
        val job = scope.launch { block() }
        trackedJobs += job
        job.invokeOnCompletion { trackedJobs.remove(job) }
    }

    /** Wait until every read launched so far has completed (test-only). */
    suspend fun awaitIdle() {
        while (true) {
            val pending = synchronized(trackedJobs) { trackedJobs.toList() }
            if (pending.isEmpty()) {
                return
            }
            pending.joinAll()
        }
    }

    private fun Throwable.toCoreError(): CoreError = when (this) {
        is CoreError -> this
        else -> CoreError.Unexpected(message ?: javaClass.simpleName, this)
    }

    /**
     * Renders the displayed month's report and hands the Sharesheet intent
     * to the UI (T-CAL-SHARE-01). A failed render surfaces Retry without
     * opening the Sharesheet.
     *
     * Issue #16: the PDF bytes come from the shared renderer through the
     * bridge (no phone-side rendering), and the attachment carries the
     * standard dated name `[YYYY-MM-DD] Use or Lose Monthly Leave
     * Calendar.pdf` that the bridge returns with the artifact.
     */
    fun shareMonth() {
        val month = _state.value.displayMonth ?: return
        val application = this.application ?: return
        _state.update { it.copy(shareError = false, shareIntent = null) }
        launchRead {
            val outcome = runCatching {
                val snapshot = (store.open() as? OpenResult.Ready)?.snapshot
                    ?: error("The store cannot be read.")
                val files = org.json.JSONObject()
                for ((name, text) in snapshot.files) {
                    files.put(name, text)
                }
                // The leave year is the covering year of the displayed month;
                // its trailing January belongs to the NEXT calendar year
                // (issue #16 fix: pass the displayed calendar year through).
                val monthStart = month.atDay(1)
                val monthEnd = month.atEndOfMonth()
                val covering = years.values.firstOrNull { monthStart <= it.end && monthEnd >= it.start }
                    ?: error("No leave year covers ${month.atDay(1)}.")
                val today = timeSource.today()
                // The PDF follows Today (T-CAL-SHARE-01): the displayed
                // Calendar month, but balances as of the real current date -
                // never the balance card's custom date.
                val artifact = bridge.renderArtifact(
                    org.json.JSONObject()
                        .put("format", "pdf")
                        .put("files", files)
                        .put("year", covering.year)
                        .put("month", month.monthValue)
                        .put("calendar_year", month.year)
                        .put("local_date", today.toString()),
                )
                val cache = com.westmouthbay.useorlose.share.ReportShareCache(application)
                val visibleName = artifact.name
                    ?: "use-or-lose-${month.year}-${month.monthValue.toString().padStart(2, '0')}.pdf"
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

    /** Applies the edited calendar display preferences (I18 T-PREF-CAL-01). */
    fun onDisplaySettingsChanged(settings: CalendarDisplaySettings) {
        _state.update { it.copy(displaySettings = settings) }
    }

    /** Clears the one-shot Sharesheet handoff after the UI launches it. */
    fun consumeShareIntent() {
        _state.update { it.copy(shareIntent = null) }
    }

    companion object {
        /** Activity-scoped factory over the composition root (I05-02 wiring). */
        fun factory(dependencies: AppDependencies): ViewModelProvider.Factory = viewModelFactory {
            initializer {
                CalendarViewModel(
                    bridge = dependencies.bridge,
                    creation = CreationBridge(),
                    maintenance = MaintenanceBridge(),
                    store = dependencies.store,
                    timeSource = dependencies.timeSource,
                    displaySettings = dependencies.displaySettings,
                    application = dependencies.appContext,
                )
            }
        }
    }
}
