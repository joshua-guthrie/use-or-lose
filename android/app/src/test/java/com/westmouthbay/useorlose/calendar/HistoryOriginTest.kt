package com.westmouthbay.useorlose.calendar

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/**
 * The generated-row provenance mapping: each system source resolves to its
 * maintenance workflow, explicit sources take precedence, and rows without a
 * stored year or a recognized provenance get no origin action.
 */
class HistoryOriginTest {

    @Test
    fun expirationSourcesResolveToExpirations() {
        val engine = resolveHistoryOrigin("expiration-engine", 2026, generated = false)
        assertEquals(HistoryOriginKind.EXPIRATIONS, engine?.kind)
        assertEquals(2026, engine?.year)

        // Explicit provenance wins over the generic generated flag.
        val rollover = resolveHistoryOrigin("expiration-rollover", 2027, generated = true)
        assertEquals(HistoryOriginKind.EXPIRATIONS, rollover?.kind)
        assertEquals(2027, rollover?.year)
    }

    @Test
    fun forcedBalanceResolvesToForceBalance() {
        val origin = resolveHistoryOrigin("forced-balance", 2026, generated = true)
        assertEquals(HistoryOriginKind.FORCE_BALANCE, origin?.kind)
        assertEquals(2026, origin?.year)
    }

    @Test
    fun carryoverResolvesOnlyWhenGenerated() {
        val generated = resolveHistoryOrigin("carryover", 2026, generated = true)
        assertEquals(HistoryOriginKind.CARRYOVER, generated?.kind)
        assertEquals(2026, generated?.year)

        assertNull(resolveHistoryOrigin("carryover", 2026, generated = false))
    }

    @Test
    fun autoAccrualResolvesToTheAccrualEditor() {
        val origin = resolveHistoryOrigin("auto_accrual", 2026, generated = true)
        assertEquals(HistoryOriginKind.ACCRUAL, origin?.kind)
        assertEquals(2026, origin?.year)
    }

    @Test
    fun missingYearOrUnknownProvenanceGetsNoOrigin() {
        assertNull(resolveHistoryOrigin("auto_accrual", null, generated = true))
        assertNull(resolveHistoryOrigin("manual", 2026, generated = true))
        assertNull(resolveHistoryOrigin(null, 2026, generated = true))
        assertNull(resolveHistoryOrigin("something-else", 2026, generated = false))
    }
}
