package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.CategoryMovements
import com.westmouthbay.useorlose.core.CategoryTotals
import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * H-8/ACCT-006 (A03): the period card's totals rule. A PRESENT movement
 * breakdown is authoritative — a category missing from it is a verified
 * zero, never the gross rollup (and never a missing-key crash); an ABSENT
 * breakdown keeps the legacy totals for old payloads.
 */
class PeriodCardTotalsTest {

    private fun totals(earned: Double, used: Double) =
        CategoryTotals(earned = earned, used = used, worked = 0.0, net = earned - used)

    private fun movements(earned: Double, used: Double) = CategoryMovements(
        earned = earned,
        used = used,
        expired = 0.0,
        forfeited = 0.0,
        paidOut = 0.0,
        adjustment = 0.0,
        availabilityOnly = 0.0,
        opening = 0.0,
        closing = earned - used,
        availableClosing = earned - used,
    )

    @Test
    fun categoryInsideAPresentBreakdownUsesTheBreakdownBuckets() {
        val pair = periodCardTotals(
            totals(8.0, 8.0),
            mapOf("overtime" to movements(0.0, 0.0), "travel_comp" to movements(8.0, 0.0)),
            "travel_comp",
        )
        assertEquals(8.0, pair.first, 0.0)
        assertEquals(0.0, pair.second, 0.0)
    }

    @Test
    fun categoryMissingFromAPresentBreakdownIsAVerifiedZeroNeverTheGrossRollup() {
        // The overtime-only probe: legacy earned=8/worked=8 with a present,
        // empty movements map. The card must show zero, not the legacy 8.
        val pair = periodCardTotals(totals(8.0, 8.0), emptyMap(), "overtime")
        assertEquals(0.0, pair.first, 0.0)
        assertEquals(0.0, pair.second, 0.0)
    }

    @Test
    fun absentBreakdownKeepsTheLegacyTotalsForOldPayloads() {
        val pair = periodCardTotals(totals(6.0, 2.0), null, "annual")
        assertEquals(6.0, pair.first, 0.0)
        assertEquals(2.0, pair.second, 0.0)
    }
}
