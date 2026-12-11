package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.ParentalSummary
import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * Issue #75: the Calendar card's four-slot value resolution — balance keys
 * read the dated balances (zero when missing), ppl/fmla read the parental
 * summary, and every usage-tracking category is always 0.00 h. The card
 * never renders Unavailable.
 */
class BalancePresentationSummaryTest {

    private val balances = mapOf(
        "annual" to 90.0,
        "credit" to 4.0,
        "holiday" to 3.0,
        "overtime" to 2.0,
    )

    @Test
    fun balanceTrackedKeysReadTheDatedBalances() {
        assertEquals(
            BalancePresentation.BalanceValue.Hours(90.0),
            BalancePresentation.summaryValue("annual", balances, null),
        )
        assertEquals(
            BalancePresentation.BalanceValue.Hours(4.0),
            BalancePresentation.summaryValue("credit", balances, null),
        )
    }

    @Test
    fun missingBalanceTrackedKeysShowZero() {
        assertEquals(
            BalancePresentation.BalanceValue.Hours(0.0),
            BalancePresentation.summaryValue("comp", balances, null),
        )
        assertEquals(
            BalancePresentation.BalanceValue.Hours(0.0),
            BalancePresentation.summaryValue("travel_comp", emptyMap(), null),
        )
    }

    @Test
    fun pplAndFmlaReadTheParentalSummaryAndFallBackToZero() {
        val parental = ParentalSummary(pplAvailableHours = 60.0, fmlaRemainingHours = 120.0)
        assertEquals(
            BalancePresentation.BalanceValue.Hours(60.0),
            BalancePresentation.summaryValue("ppl", balances, parental),
        )
        assertEquals(
            BalancePresentation.BalanceValue.Hours(120.0),
            BalancePresentation.summaryValue("fmla", balances, parental),
        )
        assertEquals(
            BalancePresentation.BalanceValue.Hours(0.0),
            BalancePresentation.summaryValue("ppl", balances, null),
        )
        assertEquals(
            BalancePresentation.BalanceValue.Hours(0.0),
            BalancePresentation.summaryValue("fmla", balances, ParentalSummary(null, null)),
        )
    }

    @Test
    fun usageTrackingCategoriesAreAlwaysZeroEvenWhenReported() {
        // holiday and overtime have no balance data on the card surface:
        // the dated balances may report usage, but the card slot is 0.00 h.
        assertEquals(
            BalancePresentation.BalanceValue.Hours(0.0),
            BalancePresentation.summaryValue("holiday", balances, null),
        )
        assertEquals(
            BalancePresentation.BalanceValue.Hours(0.0),
            BalancePresentation.summaryValue("overtime", balances, null),
        )
        assertEquals(
            BalancePresentation.BalanceValue.Hours(0.0),
            BalancePresentation.summaryValue("admin", emptyMap(), null),
        )
        assertEquals(
            BalancePresentation.BalanceValue.Hours(0.0),
            BalancePresentation.summaryValue("court", emptyMap(), null),
        )
    }
}
