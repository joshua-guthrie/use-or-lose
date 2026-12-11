package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextClearance
import androidx.compose.ui.test.performTextInput
import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.json.JSONObject

/**
 * The I10 maintenance flows on the device: the 02-02 warning card and
 * acknowledgment, force balance, and the year-end forecast line.
 */
class MaintenanceFlowTest : CalendarUiTestBase() {

    override fun fixtureAssets(): List<String> = CalendarDeveloperConfig.historyFixtureAssets

    override fun assetPrefix(): String = CalendarDeveloperConfig.HISTORY_FIXTURE_PREFIX

    override fun fixtureBalanceText(): String = "100.00 h"

    @Test
    fun staleCarryoverWarningKeepsTheYearAsIs() {
        setAppContent()
        waitForBalanceCard()
        // The displayed month is January 2026; browse to January 2027 where
        // the linked successor is stale (the source gained a Jan 9 row).
        composeRule.onNodeWithTag("calendar_month_selector").performClick()
        composeRule.onNodeWithText("2026").performClick()
        composeRule.onNodeWithText("2027").performClick()
        composeRule.onNodeWithText("January").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("January 2027").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("carryover_warning")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("2026 changed after 2027 was created.", substring = true)
            .assertIsDisplayed()

        composeRule.onNodeWithTag("carryover_keep").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("carryover_warning")).fetchSemanticsNodes().isEmpty()
        }
        // The acknowledgment marker lands on the 2027 ledger; the card hides
        // before the publish completes, so poll the store for the marker.
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        val deadline = System.currentTimeMillis() + 20_000L
        var acked = ""
        while (System.currentTimeMillis() < deadline && acked.isBlank()) {
            val files = runBlocking {
                val opened = coordinator.open()
                (opened as com.westmouthbay.useorlose.storage.OpenResult.Ready).snapshot.files
            }
            val target = JSONObject(files.getValue("leave_years/2027.json"))
            acked = target.getJSONObject("initialization").optString("acknowledged_source_fingerprint")
            if (acked.isBlank()) {
                Thread.sleep(250)
            }
        }
        assertTrue(acked.isNotBlank())
    }

    @Test
    fun carryoverReviewShowsTheSuccessorAndAppliesOnlyItsLedger() {
        val before = runBlocking { (dependencies.store.open() as OpenResult.Ready).snapshot }
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_month_selector").performClick()
        composeRule.onNodeWithText("2026").performClick()
        composeRule.onNodeWithText("2027").performClick()
        composeRule.onNodeWithText("January").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("carryover_warning")).fetchSemanticsNodes().isNotEmpty()
        }

        composeRule.onNodeWithTag("carryover_review").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("maintenance_apply")).fetchSemanticsNodes().isNotEmpty()
        }
        // The two-decimal behavior (#29/#30) renders the openings as
        // "240.00 h to 240.00 h"; this literal was stale since that change.
        composeRule.onNodeWithText("Annual leave starting balance · 240.00 h to 240.00 h").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("maintenance_apply").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("January 2027").fetchSemanticsNodes().isNotEmpty() &&
                composeRule.onAllNodes(hasTestTag("carryover_warning")).fetchSemanticsNodes().isEmpty()
        }

        val after = runBlocking { (dependencies.store.open() as OpenResult.Ready).snapshot }
        val successor = "leave_years/2027.json"
        assertEquals(before.files.filterKeys { it != successor }, after.files.filterKeys { it != successor })
        assertTrue(before.files.getValue(successor) != after.files.getValue(successor))
    }

    @Test
    fun forceBalanceRecordsTheExactAdjustment() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_menu_button").performClick()
        composeRule.onNodeWithText("Force Balance").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("maintenance_date")).fetchSemanticsNodes().isNotEmpty()
        }
        // The date field opens the Android calendar picker at the leave
        // year's January; pick day 16 and confirm.
        composeRule.onNodeWithTag("maintenance_date").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("maintenance_date_confirm")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onAllNodesWithText("16", substring = true).onFirst().performClick()
        composeRule.waitForIdle()
        val afterDay = composeRule.onAllNodes(androidx.compose.ui.test.SemanticsMatcher("all") { true })
            .fetchSemanticsNodes().map { node ->
                node.config.getOrElse(androidx.compose.ui.semantics.SemanticsProperties.Text) { listOf() }.joinToString()
            }.joinToString("\n")
        android.util.Log.e("PICKER_DEBUG3", afterDay)
        composeRule.onNodeWithTag("maintenance_date_confirm").performClick()
        composeRule.waitForIdle()
        val fieldDump = composeRule.onAllNodes(androidx.compose.ui.test.SemanticsMatcher("all") { true })
            .fetchSemanticsNodes().map { node ->
                node.config.getOrElse(androidx.compose.ui.semantics.SemanticsProperties.Text) { listOf() }.joinToString()
            }.joinToString("\n")
        android.util.Log.e("PICKER_DEBUG2", fieldDump)
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("2026-01-16").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("maintenance_category").performScrollTo().performTextInput("annual")
        composeRule.onNodeWithTag("maintenance_hours").performScrollTo().performTextInput("88.5")
        composeRule.onNodeWithTag("maintenance_reason").performScrollTo().performTextInput("Payroll review")
        composeRule.onNodeWithTag("maintenance_save").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Adjustment review").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("maintenance_apply").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("88.50 h").fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test
    fun balanceCardShowsTheYearEndForecast() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_balance_card").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("balance_use_or_lose")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("balance_use_or_lose").performScrollTo().assertIsDisplayed()
    }
}

/**
 * Evidence captures for the I10 maintenance surfaces: the 02-02 warning
 * card and the force-balance form, for the image-agent comparison.
 */
class MaintenanceVisualCaptureTest : CalendarUiTestBase() {

    override fun fixtureAssets(): List<String> = CalendarDeveloperConfig.historyFixtureAssets

    override fun assetPrefix(): String = CalendarDeveloperConfig.HISTORY_FIXTURE_PREFIX

    override fun fixtureBalanceText(): String = "100.00 h"

    @OptIn(androidx.compose.ui.test.ExperimentalTestApi::class)
    @Test
    fun captureWarningCardAndForceBalance() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_month_selector").performClick()
        composeRule.onNodeWithText("2026").performClick()
        composeRule.onNodeWithText("2027").performClick()
        composeRule.onNodeWithText("January").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("January 2027").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("carryover_warning")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.waitForIdle()
        capture("maintenance-warning")
        // Return to January 2026 so the force-balance form targets the
        // 2026 ledger (the current balance is then 100 h).
        composeRule.onNodeWithTag("calendar_month_selector").performClick()
        composeRule.onNodeWithText("2027").performClick()
        composeRule.onNodeWithText("2026").performClick()
        composeRule.onNodeWithText("January").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("January 2026").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("calendar_menu_button").performClick()
        composeRule.onNodeWithText("Force Balance").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("maintenance_date")).fetchSemanticsNodes().isNotEmpty()
        }
        // The date field opens the Android calendar picker at the leave
        // year's January; pick day 16 and confirm.
        composeRule.onNodeWithTag("maintenance_date").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("maintenance_date_confirm")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onAllNodesWithText("16", substring = true).onFirst().performClick()
        composeRule.waitForIdle()
        val afterDay = composeRule.onAllNodes(androidx.compose.ui.test.SemanticsMatcher("all") { true })
            .fetchSemanticsNodes().map { node ->
                node.config.getOrElse(androidx.compose.ui.semantics.SemanticsProperties.Text) { listOf() }.joinToString()
            }.joinToString("\n")
        android.util.Log.e("PICKER_DEBUG3", afterDay)
        composeRule.onNodeWithTag("maintenance_date_confirm").performClick()
        composeRule.waitForIdle()
        val fieldDump = composeRule.onAllNodes(androidx.compose.ui.test.SemanticsMatcher("all") { true })
            .fetchSemanticsNodes().map { node ->
                node.config.getOrElse(androidx.compose.ui.semantics.SemanticsProperties.Text) { listOf() }.joinToString()
            }.joinToString("\n")
        android.util.Log.e("PICKER_DEBUG2", fieldDump)
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("2026-01-16").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("maintenance_category").performScrollTo().performTextInput("annual")
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("maintenance_current_balance")).fetchSemanticsNodes().isNotEmpty()
        }
        capture("maintenance-force-balance")
    }

    @Test
    fun maintenanceFormsShowLeaveCategory() {
        setAppContent()
        waitForBalanceCard()
        // Force Balance and Change accrual each show the frozen Leave
        // Category field label. The #75/#86 Settings screen flattened the
        // old "Leave-year maintenance" group; the rows are now direct
        // (settings_force / settings_accrual), so the stale group tags
        // (settings_maintenance / settings_force_balance /
        // settings_accrual_change) are gone.
        openSettingsFromMenu()
        composeRule.onNodeWithTag("settings_force").performScrollTo().performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodes(hasTestTag("maintenance_category")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onAllNodesWithText("Leave Category").onFirst().assertIsDisplayed()
        // The maintenance back arrow carries only a content description
        // (no test tag); the old maintenance_back tag never existed.
        composeRule.onNodeWithContentDescription(
            InstrumentationRegistry.getInstrumentation().targetContext
                .getString(com.westmouthbay.useorlose.R.string.back_to_calendar),
        ).performClick()
        composeRule.onNodeWithTag("settings_accrual").performScrollTo().performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodes(hasTestTag("maintenance_category")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onAllNodesWithText("Leave Category").onFirst().assertIsDisplayed()
    }
}
