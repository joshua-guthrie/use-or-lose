package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.CarryoverPreview
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.CreationPreview

/** The setup screens, in order, per the annotated boards. */
enum class SetupStep {
    METHOD,
    START_FORM,
    TODAY_FORM,
    REVIEW,
    CARRYOVER_REVIEW,
}

enum class SetupKind {
    MANUAL,
    TODAY,
    CARRYOVER,
}

/** Where the auto-detected schedule defaults came from. */
enum class SetupOpmSource {
    /** No auto-detection: a successor proposal or user-edited fields. */
    NONE,

    /** The locally computed standard OPM pay period calendar (fetch failed). */
    STANDARD,

    /** The live OPM.gov leave-year fact sheet. */
    FETCHED,
}

/** Values proposed by the caller (Calendar metadata or shared-core defaults). */
data class SetupProposal(
    val year: Int,
    val leaveYearStart: String,
    /** The shared-core count, or null when the defaults could not load. */
    val payPeriods: Int?,
    val annualAccrual: String,
    val sickAccrual: String,
    /**
     * True when the schedule fields were auto-detected from the standard
     * OPM pay period calendar. The form notes the provenance only while
     * this holds; editing either schedule field clears it.
     */
    val opmDefaults: Boolean = false,
)

data class SetupUiState(
    val step: SetupStep = SetupStep.METHOD,
    val year: String = "",
    val leaveYearStart: String = "",
    /** The 26/27 choice; null until the defaults load or the user picks one. */
    val payPeriods: Int? = null,
    /**
     * The back-stack entry identity this session was begun for (I219-REV-01).
     * The screen renders a live form and can complete a flow only while the
     * state belongs to the currently composed entry, so the previous
     * session's state (including a stale `published` flag) can never render
     * or act, even on the first frame before the load starts.
     */
    val entryToken: Any? = null,
    val annualAccrual: String = "",
    val sickAccrual: String = "",
    val openings: Map<String, String> = emptyMap(),
    val todayTargets: Map<String, String> = emptyMap(),
    val showOtherOpenings: Boolean = false,
    val showOtherTargets: Boolean = false,
    val preview: CreationPreview? = null,
    val previewedFiles: Map<String, String>? = null,
    val previewKind: SetupKind? = null,
    val previewedToday: String? = null,
    /** The store generation at preview time; confirms must match it. */
    val previewedBase: String? = null,
    /** The adjacent source year the carryover choice previews, when its file exists. */
    val carryoverSourceYear: Int? = null,
    /** Why carryover is blocked, when a preview attempt failed. */
    val carryoverBlocked: String? = null,
    /** The reviewed carryover preview (fingerprint must match at confirmation). */
    val carryoverPreview: CarryoverPreview? = null,
    /** The explicit 26/27 schedule override reviewed for this carryover, if any. */
    val carryoverPayPeriods: Int? = null,
    /**
     * The explicit schedule-profile choice (D1). Standard credits 10 annual
     * hours in the final period of the six-hour tier; custom stays flat.
     * Only a fresh store (no saved config) offers the choice — an existing
     * store's saved profile governs the new year.
     */
    val standardSchedule: Boolean = true,
    /** Whether the store already has a saved config (null until known). */
    val storeHasConfig: Boolean? = null,
    /** The injected local day for the Today choice and its review. */
    val todayIso: String? = null,
    val loading: Boolean = false,
    /**
     * True while the setup-defaults proposal load is in flight for this
     * destination entry. The form is gated on it (loading feedback instead
     * of a live form) and the completion effect ignores any stale published
     * flag until a publish happens inside the current session (I219-REV-01).
     */
    val defaultsLoading: Boolean = false,
    val error: CoreError? = null,
    /**
     * Field-level validation errors keyed by field id: "start", "annual" and
     * "sick" for the schedule and accrual fields, and "hours:<category>" for
     * a balance entry that does not parse. Rendered under the offending
     * field so the user can fix exactly what is wrong.
     */
    val fieldErrors: Map<String, String> = emptyMap(),
    /**
     * Where the auto-detected schedule defaults came from: the live OPM.gov
     * fact sheet, the locally computed standard calendar, or nothing (a
     * successor proposal or user-edited fields). Editing either schedule
     * field clears it to [SetupOpmSource.NONE].
     */
    val opmSource: SetupOpmSource = SetupOpmSource.NONE,
    val published: Boolean = false,
    val stale: Boolean = false,
    /** The originating context: an uncovered balance date, or null for welcome. */
    val resumeDate: String? = null,
) {
    /** The balance categories offered under "Other starting balances". */
    companion object {
        val OTHER_CATEGORIES = listOf(
            "comp", "credit", "travel_comp", "time_off_award", "religious_comp", "restored_annual",
        )
    }
}

/** True when the state belongs to the currently composed setup entry. */
fun SetupUiState.isCurrentEntry(entryId: Any?): Boolean = entryId != null && entryToken == entryId
