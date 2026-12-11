package com.westmouthbay.useorlose.calendar

import java.time.DayOfWeek

/**
 * Calendar display choices consumed by the month grid, markers, balance
 * picker and the Calendar balance card. I05 ships the defaults; I18 replaces
 * them with persisted preferences. The balance picker always shows pay-period
 * ends regardless of [showPayPeriodEnds], which only affects the main
 * Calendar. Issue #75 adds [summaryCategories]: the configured order of the
 * 19-category pool, whose first four entries are the Calendar card's summary
 * slots (left to right).
 */
data class CalendarDisplaySettings(
    val showHolidays: Boolean = true,
    val showPaydays: Boolean = true,
    val showPayPeriodEnds: Boolean = true,
    val showAccruals: Boolean = true,
    val weekStart: DayOfWeek = DayOfWeek.SUNDAY,
    val summaryCategories: List<String> = DEFAULT_SUMMARY_CATEGORIES,
) {
    companion object {
        /**
         * Issue #75: the single source of truth for the configured order of
         * every category in the registry (all 19, per the owner decision).
         * The first four are the card's default summary slots; the remaining
         * fifteen follow sorted A–Z by key. Used for the first-launch
         * default, the reconcile-on-load step and the Settings sub-screen's
         * initial list.
         */
        val DEFAULT_SUMMARY_CATEGORIES: List<String> = listOf(
            "annual", "sick", "credit", "comp",
            "admin", "court", "excused", "flex", "fmla", "holiday", "lwop",
            "military", "other", "overtime", "ppl", "religious_comp",
            "restored_annual", "time_off_award", "travel_comp",
        )
    }
}
