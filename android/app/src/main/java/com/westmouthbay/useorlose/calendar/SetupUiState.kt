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

/** Values proposed by the caller (Calendar metadata or defaults). */
data class SetupProposal(
    val year: Int,
    val leaveYearStart: String,
    val payPeriods: Int,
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
    val payPeriods: Int = 26,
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
    /** The injected local day for the Today choice and its review. */
    val todayIso: String? = null,
    val loading: Boolean = false,
    val error: CoreError? = null,
    /**
     * Field-level validation errors keyed by field id: "start", "annual" and
     * "sick" for the schedule and accrual fields, and "hours:<category>" for
     * a balance entry that does not parse. Rendered under the offending
     * field so the user can fix exactly what is wrong.
     */
    val fieldErrors: Map<String, String> = emptyMap(),
    /**
     * True while the schedule fields still hold the auto-detected OPM
     * defaults; cleared when the user edits either of them.
     */
    val opmDefaults: Boolean = false,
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
