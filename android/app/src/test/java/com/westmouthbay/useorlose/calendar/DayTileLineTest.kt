package com.westmouthbay.useorlose.calendar

import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * Issue #183 (D4): day tiles keep the compact form introduced by issue
 * #35 - insignificant trailing zeros are trimmed so the longer two- and
 * three-letter abbreviations fit on one line - but the value is rounded to
 * hundredths with ties away from zero first, and never to tenths. A value
 * like 1.25 that cannot be trimmed stays at full hundredths precision.
 */
class DayTileLineTest {

    @Test
    fun twoAndThreeLetterAbbreviationsTrimInsignificantZeros() {
        assertEquals("Cr +1.5", BalancePresentation.formatDayTileLine("Cr +1.50"))
        assertEquals("Hol \u22128", BalancePresentation.formatDayTileLine("Hol -8.00"))
        assertEquals("OT +0", BalancePresentation.formatDayTileLine("OT +0.00"))
    }

    @Test
    fun longAbbreviationsTrimTheirWholeHourValues() {
        // The two longest frozen codes: five letters ("Admin") and three
        // ("TOA"). A whole hour keeps no ".0" tail on the tile.
        assertEquals("Admin \u22121", BalancePresentation.formatDayTileLine("Admin -1.00"))
        assertEquals("TOA \u22123", BalancePresentation.formatDayTileLine("TOA -3.00"))
        assertEquals("Court \u22121", BalancePresentation.formatDayTileLine("Court -1.00"))
    }

    @Test
    fun singleLetterAbbreviationsTrimInsignificantZeros() {
        assertEquals("A \u22128", BalancePresentation.formatDayTileLine("A -8.00"))
        assertEquals("S \u22123", BalancePresentation.formatDayTileLine("S -3.00"))
        assertEquals("A +6", BalancePresentation.formatDayTileLine("A +6.00"))
        assertEquals("S +4", BalancePresentation.formatDayTileLine("S +4.00"))
    }

    @Test
    fun hoursNeverRoundToTenths() {
        // D4 (#183): the tile keeps hundredths precision; it must not
        // round 1.25 to "1.3" the way the old one-decimal tile did.
        assertEquals("Cr +1.25", BalancePresentation.formatDayTileLine("Cr +1.25"))
        assertEquals("A \u22121.25", BalancePresentation.formatDayTileLine("A -1.25"))
        assertEquals("A +188.1", BalancePresentation.formatDayTileLine("A +188.10"))
    }

    @Test
    fun longerCoreDecimalsRoundToHundredthsAwayFromZero() {
        // If the core ever sends more than two decimals, the tile rounds to
        // hundredths with ties away from zero before trimming.
        assertEquals("Cr +1.13", BalancePresentation.formatDayTileLine("Cr +1.125"))
        assertEquals("A \u22121.01", BalancePresentation.formatDayTileLine("A -1.005"))
        // A magnitude that rounds to zero is positive zero, never "-0".
        assertEquals("A +0", BalancePresentation.formatDayTileLine("A -0.004"))
    }

    @Test
    fun linesWithoutSignedHoursPassThroughUnchanged() {
        assertEquals("New Year's Day", BalancePresentation.formatDayTileLine("New Year's Day"))
        assertEquals("A", BalancePresentation.formatDayTileLine("A"))
        assertEquals("A \u2212", BalancePresentation.formatDayTileLine("A -"))
    }

    @Test
    fun everyOtherSurfaceKeepsTwoDecimals() {
        assertEquals("188.10", BalancePresentation.formatHours(188.10))
        assertEquals("-8.00", BalancePresentation.formatHours(-8.0))
        assertEquals("A \u22128.00", BalancePresentation.formatDisplayLine("A -8.00"))
        assertEquals("S +4.50", BalancePresentation.formatDisplayLine("S +4.50"))
    }
}
