package com.westmouthbay.useorlose.core

import java.time.LocalDate

/**
 * The standard OPM biweekly pay period calendar, computed locally.
 *
 * The app is offline by design (no INTERNET permission), so nothing is
 * fetched from OPM. Instead the leave-year grid is derived from OPM's
 * published calendar: pay periods run on a perpetual 14-day cycle, and the
 * leave year for a calendar year starts on the first pay-period boundary on
 * or after January 1. The cycle is anchored to the published leave-year
 * 2026 pay period 1 (2026-01-11), which reproduces the official calendar for
 * every year:
 *
 *  - 2023 starts 2023-01-01 (27 pay periods)
 *  - 2026 starts 2026-01-11 (26)
 *  - 2027 starts 2027-01-10 (26)
 *  - 2028 starts 2028-01-09 (26)
 *
 * These defaults are a convenience; the setup form keeps them fully
 * editable, and a schedule that deviates from the standard grid is never
 * corrected silently.
 */
object OpmSchedule {

    /** OPM leave year 2026 pay period 1 began on this Sunday. */
    private val ANCHOR: LocalDate = LocalDate.of(2026, 1, 11)

    /** The first pay-period boundary on or after January 1 of [year]. */
    fun leaveYearStartFor(year: Int): LocalDate {
        val january1 = LocalDate.of(year, 1, 1)
        val offsetDays = java.time.temporal.ChronoUnit.DAYS.between(ANCHOR, january1)
        var boundary = ANCHOR.plusDays(14L * Math.floorDiv(offsetDays, 14))
        if (boundary.isBefore(january1)) {
            boundary = boundary.plusDays(14)
        }
        return boundary
    }

    /**
     * The number of complete biweekly pay periods in the leave year that
     * starts on [start], mirroring the shared core's
     * `leave_year_period_count`: 26, or 27 in a year whose period boundary
     * falls on New Year's Day.
     */
    fun payPeriodCountFor(start: LocalDate, year: Int): Int {
        val nextJanuary1 = LocalDate.of(year + 1, 1, 1)
        val days = java.time.temporal.ChronoUnit.DAYS.between(start, nextJanuary1)
        return Math.floorDiv(days + 13L, 14L).toInt()
    }
}
