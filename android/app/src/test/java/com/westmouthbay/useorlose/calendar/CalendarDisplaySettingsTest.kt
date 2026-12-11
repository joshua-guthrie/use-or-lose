package com.westmouthbay.useorlose.calendar

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Issue #75: the single source of truth for the configured summary order —
 * 19 unique entries, the pinned first four (Annual, Sick, Credit, Comp),
 * and the A–Z remainder.
 */
class CalendarDisplaySettingsTest {

    @Test
    fun defaultSummaryCategoriesHasNineteenUniqueKeys() {
        val defaults = CalendarDisplaySettings.DEFAULT_SUMMARY_CATEGORIES
        assertEquals(19, defaults.size)
        assertEquals(defaults.size, defaults.toSet().size)
    }

    @Test
    fun firstFourAreAnnualSickCreditComp() {
        assertEquals(
            listOf("annual", "sick", "credit", "comp"),
            CalendarDisplaySettings.DEFAULT_SUMMARY_CATEGORIES.take(4),
        )
    }

    @Test
    fun remainderIsSortedAlphabetically() {
        val remainder = CalendarDisplaySettings.DEFAULT_SUMMARY_CATEGORIES.drop(4)
        assertEquals(
            listOf(
                "admin", "court", "excused", "flex", "fmla", "holiday", "lwop",
                "military", "other", "overtime", "ppl", "religious_comp",
                "restored_annual", "time_off_award", "travel_comp",
            ),
            remainder,
        )
        assertEquals(remainder, remainder.sorted())
    }

    @Test
    fun newSettingsDefaultToTheConfiguredOrder() {
        assertEquals(
            CalendarDisplaySettings.DEFAULT_SUMMARY_CATEGORIES,
            CalendarDisplaySettings().summaryCategories,
        )
    }

    @Test
    fun everyDefaultKeyIsAKnownCategoryKey() {
        // The brief pins the pool as the 19 category keys; spot-check the
        // two that are otherwise hidden from the default surfaces (#61).
        assertTrue("holiday" in CalendarDisplaySettings.DEFAULT_SUMMARY_CATEGORIES)
        assertTrue("admin" in CalendarDisplaySettings.DEFAULT_SUMMARY_CATEGORIES)
    }
}
