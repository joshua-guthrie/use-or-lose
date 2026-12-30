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

/**
 * The accrual rate choices offered in the year setup (I277). Presets submit
 * their exact hours; only [CUSTOM] exposes the numeric input.
 */
enum class AccrualRateChoice(val presetHours: Double?) {
    FOUR(4.0),
    SIX(6.0),
    EIGHT(8.0),
    CUSTOM(null);

    companion object {
        /** The annual menu: 4, 6, 8 and Custom. */
        val ANNUAL_CHOICES = listOf(FOUR, SIX, EIGHT, CUSTOM)

        /** The sick menu: 4 and Custom only. */
        val SICK_CHOICES = listOf(FOUR, CUSTOM)
    }
}

/**
 * The rate selection a saved or suggested accrual maps to, against that
 * category's own menu (I277). Values that match one of the category's
 * presets exactly (4, 4.0, 4.00, …) select that preset; any other saved
 * value stays in Custom with its lossless text, so 5.9999 is never rounded
 * into six and a saved sick six or eight (no such sick preset) stays Custom.
 */
fun accrualRateChoiceFor(text: String, choices: List<AccrualRateChoice>): AccrualRateChoice? {
    val value = text.trim().toBigDecimalOrNull() ?: return null
    for (choice in choices) {
        val preset = choice.presetHours ?: continue
        if (value.compareTo(java.math.BigDecimal.valueOf(preset)) == 0) {
            return choice
        }
    }
    return AccrualRateChoice.CUSTOM.takeIf { it in choices }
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
    /**
     * The selected annual accrual rate choice, or null when no suggestion
     * matched and the user has not picked one yet (I277). Only
     * [AccrualRateChoice.CUSTOM] exposes [annualCustom]; a preset submits its
     * exact hours and ignores the hidden Custom text.
     */
    val annualRate: AccrualRateChoice? = null,
    /** The annual Custom rate text, kept only while the choice is Custom. */
    val annualCustom: String = "",
    /** The selected sick accrual rate choice (4 or Custom), or null. */
    val sickRate: AccrualRateChoice? = null,
    /** The sick Custom rate text, kept only while the choice is Custom. */
    val sickCustom: String = "",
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

/**
 * Field-error keys the setup screen resolves to localized strings. The rate
 * validation copy comes from resources instead of hard-coded English, while
 * the screen keeps the existing field-error mechanism (I277-REV-05).
 */
object SetupRateErrors {
    const val CHOOSE_ANNUAL = "rate:annual:choose"
    const val CHOOSE_SICK = "rate:sick:choose"
    const val INVALID = "rate:invalid"
}
