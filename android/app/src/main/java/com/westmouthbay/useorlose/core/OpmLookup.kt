package com.westmouthbay.useorlose.core

import java.time.LocalDate

/**
 * The OPM-published leave-year beginning date and its period count,
 * computed by the shared Python core (`mode=published_schedule`). The
 * count rides with the date so the setup form never recomputes the grid
 * on the phone.
 */
data class PublishedLeaveYearSchedule(
    val leaveYearStart: LocalDate,
    val payPeriodCount: Int,
)

/**
 * The OPM leave-year lookup seam for the setup flow. Production wires this
 * to the shared core's fact-sheet fetch through the creation bridge
 * (`CreationRead.publishedSchedule`); any failure returns null silently and
 * the locally computed standard calendar stays in place. Tests inject fakes.
 */
fun interface OpmLeaveYearLookup {
    suspend fun leaveYearScheduleFor(year: Int): PublishedLeaveYearSchedule?
}

/** The production lookup is inert by default so tests stay offline-safe. */
val OpmLeaveYearLookupNoOp = OpmLeaveYearLookup { null }
