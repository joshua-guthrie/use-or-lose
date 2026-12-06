package com.westmouthbay.useorlose.core

import java.time.LocalDate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class OpmScheduleTest {

    @Test
    fun leaveYearStartMatchesThePublishedOpmCalendar() {
        assertEquals(LocalDate.of(2023, 1, 1), OpmSchedule.leaveYearStartFor(2023))
        assertEquals(LocalDate.of(2026, 1, 11), OpmSchedule.leaveYearStartFor(2026))
        assertEquals(LocalDate.of(2027, 1, 10), OpmSchedule.leaveYearStartFor(2027))
        assertEquals(LocalDate.of(2028, 1, 9), OpmSchedule.leaveYearStartFor(2028))
        assertEquals(LocalDate.of(2033, 1, 2), OpmSchedule.leaveYearStartFor(2033))
    }

    @Test
    fun payPeriodCountTracksTheLeaveYearBoundaries() {
        assertEquals(27, OpmSchedule.payPeriodCountFor(LocalDate.of(2023, 1, 1), 2023))
        assertEquals(26, OpmSchedule.payPeriodCountFor(LocalDate.of(2026, 1, 11), 2026))
        assertEquals(26, OpmSchedule.payPeriodCountFor(LocalDate.of(2027, 1, 10), 2027))
        assertEquals(26, OpmSchedule.payPeriodCountFor(LocalDate.of(2028, 1, 9), 2028))
        assertEquals(26, OpmSchedule.payPeriodCountFor(LocalDate.of(2033, 1, 2), 2033))
    }

    @Test
    fun startDateAlwaysFallsOnOrAfterJanuaryFirst() {
        for (year in 2020..2040) {
            val start = OpmSchedule.leaveYearStartFor(year)
            assertTrue(!start.isBefore(LocalDate.of(year, 1, 1)))
            assertTrue(start.isBefore(LocalDate.of(year, 1, 1).plusDays(14)))
            val count = OpmSchedule.payPeriodCountFor(start, year)
            assertTrue(count in 26..27)
        }
    }
}
