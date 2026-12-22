package com.westmouthbay.useorlose.calendar

import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * Issue #183 (owner decision D4): every phone surface rounds a displayed
 * hour quantity to the nearest hundredth with ties away from zero. The
 * expected strings below are hand-written literals - no test computes a
 * tie value with the formatter it exercises.
 */
class HourDisplayRoundingTest {

    @Test
    fun tiesRoundAwayFromZero() {
        assertEquals("1.13", BalancePresentation.formatHours(1.125))
        assertEquals("-1.13", BalancePresentation.formatHours(-1.125))
        assertEquals("1.01", BalancePresentation.formatHours(1.005))
        assertEquals("-1.01", BalancePresentation.formatHours(-1.005))
    }

    @Test
    fun otherHundredthsDecisionsMatchTheOracle() {
        assertEquals("2.68", BalancePresentation.formatHours(2.675))
        assertEquals("0.00", BalancePresentation.formatHours(0.004))
        assertEquals("0.01", BalancePresentation.formatHours(0.005))
        assertEquals("-2.25", BalancePresentation.formatHours(-2.254))
    }

    @Test
    fun wholeAndQuarterHoursKeepTwoDecimals() {
        assertEquals("90.00", BalancePresentation.formatHours(90.0))
        assertEquals("2.25", BalancePresentation.formatHours(2.25))
        assertEquals("188.10", BalancePresentation.formatHours(188.10))
        assertEquals("-8.00", BalancePresentation.formatHours(-8.0))
    }

    @Test
    fun valuesThatRoundToZeroShowPositiveZero() {
        // D4: a tiny negative quantity must never display as "-0.00".
        assertEquals("0.00", BalancePresentation.formatHours(-0.004))
        assertEquals("0.00", BalancePresentation.formatHours(0.0))
        assertEquals("0.00", BalancePresentation.formatHours(-0.0))
    }

    @Test
    fun compactTileNeverShowsANegativeZero() {
        assertEquals("A +0", BalancePresentation.formatDayTileLine("A +0.00"))
        assertEquals("A +0", BalancePresentation.formatDayTileLine("A -0.00"))
        assertEquals("Cr +0", BalancePresentation.formatDayTileLine("Cr +0.004"))
    }

    @Test
    fun nonFiniteDoublesKeepTheHistoricalShape() {
        // JSON payloads never carry non-finite numbers; if one ever
        // reaches the formatter it keeps the old %f shape instead of
        // crashing the BigDecimal path.
        assertEquals("NaN", BalancePresentation.formatHours(Double.NaN))
        assertEquals("Infinity", BalancePresentation.formatHours(Double.POSITIVE_INFINITY))
        assertEquals("-Infinity", BalancePresentation.formatHours(Double.NEGATIVE_INFINITY))
    }
}
