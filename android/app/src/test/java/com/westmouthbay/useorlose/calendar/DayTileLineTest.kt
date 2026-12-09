package com.westmouthbay.useorlose.calendar

import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * Issue #35: calendar day tiles round their hours to one decimal place so
 * the longer two- and three-letter abbreviations and their values fit on
 * one line. Every other surface keeps the two-decimal formatting.
 */
class DayTileLineTest {

    @Test
    fun twoAndThreeLetterAbbreviationsKeepTheirHoursAtOneDecimal() {
        assertEquals("Cr +1.5", BalancePresentation.formatDayTileLine("Cr +1.50"))
        assertEquals("Hol \u22128.0", BalancePresentation.formatDayTileLine("Hol -8.00"))
        assertEquals("OT +0.0", BalancePresentation.formatDayTileLine("OT +0.00"))
    }

    @Test
    fun longAbbreviationsKeepTheirFullHoursAtOneDecimal() {
        // The two longest frozen codes: five letters ("Admin") and three
        // ("TOA"). The trailing zero must survive, unlike the pre-fix
        // tiles that clipped "Admin -1.0" to "Admin -1.".
        assertEquals("Admin \u22121.0", BalancePresentation.formatDayTileLine("Admin -1.00"))
        assertEquals("TOA \u22123.0", BalancePresentation.formatDayTileLine("TOA -3.00"))
        assertEquals("Court \u22121.0", BalancePresentation.formatDayTileLine("Court -1.00"))
    }

    @Test
    fun singleLetterAbbreviationsAlsoShowOneDecimal() {
        assertEquals("A \u22128.0", BalancePresentation.formatDayTileLine("A -8.00"))
        assertEquals("S \u22123.0", BalancePresentation.formatDayTileLine("S -3.00"))
        assertEquals("A +6.0", BalancePresentation.formatDayTileLine("A +6.00"))
        assertEquals("S +4.0", BalancePresentation.formatDayTileLine("S +4.00"))
    }

    @Test
    fun hoursRoundToTheNearestTenth() {
        assertEquals("Cr +1.3", BalancePresentation.formatDayTileLine("Cr +1.25"))
        assertEquals("A \u22121.3", BalancePresentation.formatDayTileLine("A -1.25"))
        assertEquals("A +188.1", BalancePresentation.formatDayTileLine("A +188.10"))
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
