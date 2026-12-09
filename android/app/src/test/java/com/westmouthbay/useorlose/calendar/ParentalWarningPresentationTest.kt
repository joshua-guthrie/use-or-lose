package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.core.ParentalWarning
import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * I43: the parental screen's warning mapping. Informational core codes map
 * to plain-language notices (the screen does not color them red); problems
 * the user must act on map to action text (kept red). Unknown codes fall
 * back to the core's own message so nothing silently disappears.
 */
class ParentalWarningPresentationTest {

    @Test
    fun informationalCodesBecomeNotices() {
        val notices = mapOf(
            "INCOMPLETE_FMLA_HISTORY" to R.string.parental_warning_history_incomplete,
            "UNVERIFIED_HISTORICAL_TOUR" to R.string.parental_warning_unverified_tour,
            "PROVISIONAL_FMLA_USAGE" to R.string.parental_warning_provisional,
        )
        notices.forEach { (code, messageRes) ->
            val presentation = ParentalWarning(code, "core text").presentation()
            assertEquals(ParentalWarningPresentation.Notice(messageRes), presentation)
        }
    }

    @Test
    fun problemCodesBecomeActions() {
        val actions = mapOf(
            "FMLA_LIMIT_EXCEEDED" to R.string.parental_warning_limit_exceeded,
            "POSSIBLE_DUPLICATE_FMLA" to R.string.parental_warning_duplicate,
            "INVALID_PARENTAL_HISTORY" to R.string.parental_warning_invalid_history,
            "MISSING_LOT_PROVENANCE" to R.string.parental_warning_usage_no_lot,
        )
        actions.forEach { (code, messageRes) ->
            val presentation = ParentalWarning(code, "core text").presentation()
            assertEquals(ParentalWarningPresentation.Action(messageRes), presentation)
        }
    }

    @Test
    fun unknownCodeFallsBackToTheCoreMessage() {
        val presentation = ParentalWarning("SOME_FUTURE_CODE", "core text").presentation()
        assertEquals(ParentalWarningPresentation.Raw("core text"), presentation)
    }
}
