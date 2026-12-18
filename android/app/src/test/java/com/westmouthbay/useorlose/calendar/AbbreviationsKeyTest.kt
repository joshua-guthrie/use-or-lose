package com.westmouthbay.useorlose.calendar

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/**
 * Issue #135: the key's leave-entry rows are pure functions over the card
 * pool, the bridge tile-code table and the label callbacks, so these JVM
 * tests pin the derivation rules without a Context, the bridge or the
 * emulator: pool order is preserved, tile codes come from the bridge map,
 * the Calendar-hidden categories (issue #61) always render "—" (null tile
 * code), and the card/meaning columns come from the label callbacks.
 */
class AbbreviationsKeyTest {

    private val pool = listOf("annual", "admin", "holiday", "military")

    private val tileCodes = mapOf(
        "annual" to "A",
        "admin" to "Admin",
        "holiday" to "H",
        "military" to "Mil",
    )

    private val short: (String) -> String = { category -> "short-$category" }
    private val full: (String) -> String = { category -> "full-$category" }

    @Test
    fun rowsFollowThePoolOrderAndCarryTheBridgeTileCodes() {
        val rows = AbbreviationsKey.entryRows(pool, tileCodes, short, full)
        assertEquals(listOf("annual", "admin", "holiday", "military"), rows.map { it.category })
        assertEquals("A", rows[0].tileCode)
        assertEquals("Mil", rows[3].tileCode)
    }

    @Test
    fun calendarHiddenCategoriesRenderNoTileCodeEvenWhenTheTableHasOne() {
        val rows = AbbreviationsKey.entryRows(pool, tileCodes, short, full)
        val admin = rows.single { it.category == "admin" }
        val holiday = rows.single { it.category == "holiday" }
        // Issue #143: holiday is a Calendar-page category again, so its
        // tile code survives; only admin renders the em dash.
        assertNull(admin.tileCode)
        assertEquals("H", holiday.tileCode)
    }

    @Test
    fun cardAndMeaningColumnsComeFromTheLabelCallbacks() {
        val rows = AbbreviationsKey.entryRows(pool, tileCodes, short, full)
        val annual = rows.single { it.category == "annual" }
        assertEquals("short-annual", annual.cardLabel)
        assertEquals("full-annual", annual.meaning)
    }

    @Test
    fun aMissingTileCodeTableRendersEveryTileColumnAsHidden() {
        val rows = AbbreviationsKey.entryRows(pool, null, short, full)
        rows.forEach { row -> assertNull(row.tileCode) }
    }

    @Test
    fun anUnknownCategoryHasNoTileCodeButKeepsItsLabels() {
        val rows = AbbreviationsKey.entryRows(listOf("annual", "other"), tileCodes, short, full)
        val other = rows.single { it.category == "other" }
        assertNull(other.tileCode)
        assertEquals("short-other", other.cardLabel)
        assertEquals("full-other", other.meaning)
    }
}
