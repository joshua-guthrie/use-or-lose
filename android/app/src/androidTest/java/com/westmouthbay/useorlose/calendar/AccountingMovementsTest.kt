package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasAnyDescendant
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Test

/**
 * ACCT-006 on-device: one replay explains report balances and movements.
 *
 * An eight-hour travel-comp lot earned Jan 11 with an explicit Jan 13
 * deadline is overlaid on the pinned Calendar fixture (the frozen device
 * day is Jan 16, so the disposition is historical on the device). The
 * forfeiture is explained on the pay-period card as a forfeiture (never as
 * leave used), and the expiring-leave list shows the disposition status
 * with one eligibility date through the real bridge.
 */
class AccountingMovementsTest : CalendarUiTestBase() {

    override fun fixtureAssets(): List<String> = CalendarDeveloperConfig.calendarFixtureAssets

    override fun fixtureBalanceText(): String = "90.00 h"

    private fun overlayTravelLot() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        runBlocking {
            val opened = coordinator.open() as OpenResult.Ready
            val snapshot = opened.snapshot
            val ledger = JSONObject(snapshot.files.getValue("leave_years/2026.json"))
            val transactions = ledger.getJSONArray("transactions")
            transactions.put(
                JSONObject()
                    .put("id", "20260111-901")
                    .put("date", "2026-01-11")
                    .put("category", "travel_comp")
                    .put("direction", "earned")
                    .put("hours", 8.0)
                    .put("description", "travel comp")
                    .put("status", "approved")
                    .put("source", "manual")
                    .put("earned_transaction_id", JSONObject.NULL)
                    // An explicit test deadline two days after earning, so the
                    // frozen device day (2026-01-16) is already past it: the
                    // disposition is historical on the device.
                    .put("expiration_date", "2026-01-13")
                    .put("expiration_extended_at", JSONObject.NULL)
                    .put("expiration_extension_reason", JSONObject.NULL)
                    .put("expiration_pay_period", JSONObject.NULL)
                    .put("created_at", "2026-01-11T00:00:00")
                    .put("updated_at", "2026-01-11T00:00:00"),
            )
            ledger.put("transactions", transactions)
            val candidate = StoreCandidate(snapshot.files).put("leave_years/2026.json", ledger.toString())
            check(coordinator.publish(candidate, snapshot.generationId, "movements-travel-lot") is
                com.westmouthbay.useorlose.storage.PublishResult.Published) {
                "Overlaying the travel lot failed"
            }
        }
    }

    private fun pickBalanceDay(day: String) {
        val label = java.time.LocalDate.parse(day)
            .format(java.time.format.DateTimeFormatter.ofPattern("MMMM d", java.util.Locale.getDefault()))
        composeRule.onNodeWithTag("calendar_balance_card").performClick()
        composeRule.onNodeWithText("Choose date").performClick()
        waitForPickerGrid()
        composeRule.onNodeWithTag("balance_picker_day_$day").performScrollTo().performClick()
        composeRule.onNodeWithText("Show $label").performScrollTo().performClick()
    }

    @Test
    fun periodCardExplainsTheForfeitureAsAForfeitureNotUse() {
        overlayTravelLot()
        setAppContent()
        waitForBalanceCard()

        // Pay period 1 ends Jan 24; the eight travel hours were forfeited on
        // Jan 14 (the first day after the explicit Jan 13 deadline).
        pickBalanceDay("2026-01-24")

        // The expanded period card shows the loss separately from
        // earned/used, so the balance drop is never presented as leave taken.
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Pay period 1 \u00b7 Details closed")
                .fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("balance_period_card").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("8.00 forfeited")
                .fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("8.00 forfeited")
            .performScrollTo()
            .assertIsDisplayed()
        // The legacy earned/used line stays separate: the forfeiture is
        // never merged into leave taken. The category label and the totals
        // are separate text nodes on the card; the totals node reads
        // "8.00 earned · 0.00 used" (formatHours always renders two
        // decimals).
        composeRule.onNodeWithText("8.00 earned \u00b7 0.00 used")
            .performScrollTo()
            .assertIsDisplayed()
    }

    @Test
    fun expirationListShowsStatusWithoutFirstIneligibleDay() {
        overlayTravelLot()
        setAppContent()
        waitForBalanceCard()

        openSettingsFromMenu()
        composeRule.onNodeWithTag("settings_expirations").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("expiring_lot_travel_comp")).fetchSemanticsNodes().isNotEmpty()
        }
        // The settled lot keeps its inclusive deadline (Jan 13) and names
        // its disposition status - one eligibility date on the card.
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("last eligible 2026-01-13", substring = true)
                .fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("last eligible 2026-01-13", substring = true)
            .performScrollTo()
            .assertIsDisplayed()
        composeRule.onNodeWithText("Status forfeited")
            .performScrollTo()
            .assertIsDisplayed()
        // No first-ineligible text and no Jan 14 (the day after the
        // deadline) anywhere on the card.
        composeRule.onNode(
            hasTestTag("expiring_lot_travel_comp")
                and hasAnyDescendant(hasText("first ineligible", substring = true)),
        ).assertDoesNotExist()
        composeRule.onNode(
            hasTestTag("expiring_lot_travel_comp") and hasAnyDescendant(hasText("2026-01-14")),
        ).assertDoesNotExist()
    }
}
