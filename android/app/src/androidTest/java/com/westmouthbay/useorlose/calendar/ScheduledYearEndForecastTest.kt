package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assert
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * ACCT-005 (D4) on-device: the phone year-end tile shows the scheduled
 * year-end forecast — the same calculation the CLI `use-or-lose` command and
 * the month payload's `scheduled_year_end` block expose — and never the
 * accrual-only amount.
 *
 * The pinned Calendar fixture opens 2026 with 100 annual hours, 26 x 6
 * accrual and 17 scheduled annual-use hours through the inclusive close
 * (2027-01-09): the scheduled close is 100 + 156 - 17 = 239, carried 239,
 * 0 at risk — while the accrual-only alias holds future use and shows 246.
 * Charging one more future scheduled day must move the tile, and reading the
 * tile must never rewrite the stored yearly file.
 */
class ScheduledYearEndForecastTest : CalendarUiTestBase() {

    private fun deviceFiles(): Map<String, String> = runBlocking {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val store = StoreCoordinator(StorePaths.forContext(context))
        (store.open() as OpenResult.Ready).snapshot.files
    }

    private fun openBalanceViewAndWaitForTheTile() {
        composeRule.onNodeWithTag("calendar_balance_card").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithTag("balance_use_or_lose").fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test
    fun scheduledTileShowsTheSharedYearEndForecastWithItsCloseDate() {
        setAppContent()
        waitForBalanceCard()
        openBalanceViewAndWaitForTheTile()

        // 239 carried / 0 at risk: the scheduled scenario charges the future
        // scheduled rows (the accrual-only alias would show 240 carried and
        // 6 at risk), and the tile labels the close and the projected risk.
        composeRule.onNodeWithTag("balance_use_or_lose")
            .performScrollTo()
            .assert(hasText("carried 239.00 h", substring = true))
            .assert(hasText("use or lose 0.00 h", substring = true))
        composeRule.onNodeWithTag("balance_year_end_close")
            .performScrollTo()
            .assert(hasText("January 9", substring = true))
            .assertIsDisplayed()
        composeRule.onNodeWithTag("balance_year_end_state")
            .performScrollTo()
            .assert(hasText("0.00 h at risk at year end", substring = true))
            .assertIsDisplayed()
    }

    @Test
    fun chargingAnotherScheduledDayMovesTheTileAndReadsNeverRewriteTheStore() {
        seedExtraTransaction(
            date = "2026-02-10",
            id = "20260210-901",
            category = "annual",
            direction = "used",
            hours = 8.0,
        )
        setAppContent()
        waitForBalanceCard()
        val before = deviceFiles().getValue("leave_years/2026.json")

        openBalanceViewAndWaitForTheTile()
        // 239 - 8 = 231 carried; the scheduled scenario charged the future
        // row, so the tile moved (the accrual-only view would not change).
        composeRule.onNodeWithTag("balance_use_or_lose")
            .performScrollTo()
            .assert(hasText("carried 231.00 h", substring = true))
            .assert(hasText("use or lose 0.00 h", substring = true))

        // Reading the forecast never rewrites the stored yearly file.
        assertEquals(before, deviceFiles().getValue("leave_years/2026.json"))
    }
}
