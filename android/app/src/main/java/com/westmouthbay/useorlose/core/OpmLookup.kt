package com.westmouthbay.useorlose.core

import java.time.LocalDate

/**
 * The OPM leave-year lookup seam for the setup flow. Production wires this
 * to the shared core's fact-sheet fetch through the creation bridge
 * (`CreationRead.opmLeaveYearStart`); any failure returns null silently and
 * the locally computed standard calendar stays in place. Tests inject fakes.
 */
fun interface OpmLeaveYearLookup {
    suspend fun leaveYearStartFor(year: Int): LocalDate?
}

/** The production lookup is inert by default so tests stay offline-safe. */
val OpmLeaveYearLookupNoOp = OpmLeaveYearLookup { null }
