package com.westmouthbay.useorlose.calendar

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Issue #61/#143: the Calendar page grid hides admin leave; holiday leave
 * shows like any other entry (issue #143). Both categories are still
 * tracked everywhere (the day route, the Balances screen, history and
 * reports), so the filter applies to the calendar page grid only.
 */
class CalendarCategoryFilterTest {

    @Test
    fun adminStaysOffTheCalendarPageAndHolidayShows() {
        assertFalse(BalancePresentation.isHiddenOnCalendarPage("holiday"))
        assertTrue(BalancePresentation.isHiddenOnCalendarPage("admin"))
    }

    @Test
    fun everyOtherCategoryStaysOnTheCalendarPage() {
        assertFalse(BalancePresentation.isHiddenOnCalendarPage("annual"))
        assertFalse(BalancePresentation.isHiddenOnCalendarPage("sick"))
        assertFalse(BalancePresentation.isHiddenOnCalendarPage("comp"))
        assertFalse(BalancePresentation.isHiddenOnCalendarPage("credit"))
        assertFalse(BalancePresentation.isHiddenOnCalendarPage("travel_comp"))
        assertFalse(BalancePresentation.isHiddenOnCalendarPage("time_off_award"))
        assertFalse(BalancePresentation.isHiddenOnCalendarPage("restored_annual"))
        assertFalse(BalancePresentation.isHiddenOnCalendarPage("religious_comp"))
        assertFalse(BalancePresentation.isHiddenOnCalendarPage("overtime"))
        assertFalse(BalancePresentation.isHiddenOnCalendarPage("ppl"))
        assertFalse(BalancePresentation.isHiddenOnCalendarPage("fmla"))
        assertFalse(BalancePresentation.isHiddenOnCalendarPage(""))
    }

    @Test
    fun theHiddenSetHoldsExactlyAdmin() {
        assertEquals(
            setOf("admin"),
            BalancePresentation.CALENDAR_HIDDEN_CATEGORIES,
        )
    }
}
