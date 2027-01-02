package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.assert
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.onAllNodesWithTag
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
import com.westmouthbay.useorlose.storage.DeveloperFixture
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * I277 on-device: the six-tier final-period credit is applied by the Android
 * boundary itself, not by an activation setting.
 *
 * Existing data reads the corrected close (243 annual / 124 sick, carried
 * 240, 3 at risk instead of the legacy flat 239) with no activation control
 * anywhere, and the stored files stay untouched. Fresh setup chooses the
 * accrual rates directly: presets submit their exact hours, only Custom
 * exposes the numeric input, the review shows the exact rates, and the
 * created year seeds the federal final-period credit for a six tier without
 * writing any profile key into the config.
 */
class StandardAccrualProfileTest : CalendarUiTestBase() {

    private fun deviceStore(): StoreCoordinator {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        return StoreCoordinator(StorePaths.forContext(context))
    }

    private fun deviceFiles(): Map<String, String> = runBlocking {
        (deviceStore().open() as? OpenResult.Ready)?.snapshot?.files ?: emptyMap()
    }

    @Test
    fun existingDataReadsTheCorrectedCloseWithoutAnyActivation() {
        setAppContent()
        waitForBalanceCard()

        val beforeLedger = deviceFiles().getValue("leave_years/2026.json")
        val beforeConfig = deviceFiles().getValue("config.json")

        // The legacy flat-six fixture forecasts the corrected close on this
        // scheduled surface without any activation step: projected accruals
        // plus every effective scheduled row through the inclusive close.
        composeRule.onNodeWithTag("calendar_balance_card").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithTag("balance_use_or_lose").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("balance_use_or_lose")
            .performScrollTo()
            .assert(hasText("carried 240.00 h", substring = true))
            .assert(hasText("use or lose 3.00 h", substring = true))
        pressBack()

        // Reading the corrected close wrote nothing: the yearly file and the
        // config are byte-identical, and no synthetic profile was stored.
        assertEquals(beforeLedger, deviceFiles().getValue("leave_years/2026.json"))
        assertEquals(beforeConfig, deviceFiles().getValue("config.json"))
        val config = JSONObject(beforeConfig)
        val annualRules = config.optJSONObject("rules")?.optJSONObject("annual")
        assertFalse(
            "a synthetic activation year was written into the config",
            annualRules?.has("standard_schedule_from_leave_year") == true,
        )
    }

    @Test
    fun preferencesHasNoActivationFieldAndStillRendersItsFields() {
        setAppContent()
        waitForBalanceCard()
        openSettingsFromMenu()
        composeRule.onNodeWithTag("settings_preferences").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithTag("preferences_review").fetchSemanticsNodes().isNotEmpty()
        }
        // The retired activation field is gone from the Preferences form…
        assertTrue(
            "the retired standard-schedule field is still rendered",
            composeRule.onAllNodesWithTag("preferences_field_rules_annual_standard_schedule_from_leave_year")
                .fetchSemanticsNodes().isEmpty(),
        )
        // …while a non-activation preference (the saved accrual default)
        // still renders and works as before.
        assertTrue(
            "the annual accrual default field is missing",
            composeRule.onAllNodesWithTag("preferences_field_defaults_annual_leave_accrual_hours")
                .fetchSemanticsNodes().isNotEmpty(),
        )
    }
}

/** The fresh-store half: the setup flow's direct rate choices (I277). */
class StandardAccrualProfileSetupTest : CalendarUiTestBase() {

    override val importFixtureStore: Boolean = false

    private fun waitForWelcome() {
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Welcome to Use or Lose").fetchSemanticsNodes().isNotEmpty()
        }
    }

    private fun openSetupForm() {
        setAppContent()
        waitForWelcome()
        composeRule.onNodeWithTag("welcome_setup").performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Jan 11, 2026").fetchSemanticsNodes().isNotEmpty()
        }
    }

    private fun selectRate(category: String, choice: String) {
        composeRule.onNodeWithTag("setup_${category}_rate").performScrollTo().performClick()
        composeRule.onNodeWithTag("setup_${category}_option_$choice").performClick()
    }

    private fun createdFiles(): Map<String, String> = runBlocking {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        (StoreCoordinator(StorePaths.forContext(context)).open() as OpenResult.Ready).snapshot.files
    }

    private fun createdLedger(): JSONObject = JSONObject(createdFiles().getValue("leave_years/2026.json"))

    @Test
    fun allChoicesRenderAndPresetsFlowThroughReviewAndCreation() {
        openSetupForm()
        // The fresh-store suggestion selects the six/four presets.
        composeRule.onNodeWithTag("setup_annual_rate").performScrollTo().assertIsDisplayed()
        // Every annual choice is offered; only Custom reveals its input.
        selectRate("annual", "eight")
        assertFalse(
            "a preset must not expose the Custom field",
            composeRule.onAllNodesWithTag("setup_annual_custom").fetchSemanticsNodes().isNotEmpty(),
        )
        selectRate("annual", "custom")
        assertTrue(
            "the Custom choice must expose its numeric input",
            composeRule.onAllNodesWithTag("setup_annual_custom").fetchSemanticsNodes().isNotEmpty(),
        )
        // Preset -> Custom -> preset keeps the draft usable; the hidden
        // Custom text never blocks or leaks into the preset.
        composeRule.onNodeWithTag("setup_annual_custom").performScrollTo().performTextInput("not a number")
        selectRate("annual", "six")
        assertFalse(
            "switching to a preset must hide the Custom field",
            composeRule.onAllNodesWithTag("setup_annual_custom").fetchSemanticsNodes().isNotEmpty(),
        )

        composeRule.onNodeWithTag("setup_start_choice").performScrollTo().performClick()
        composeRule.onNodeWithText("Start-of-year balances").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("setup_review_action").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Review 2026 leave year").fetchSemanticsNodes().isNotEmpty()
        }
        // The review names the exact rates that will be saved.
        composeRule.onAllNodesWithText("6 h / period").onFirst().performScrollTo().assertIsDisplayed()
        composeRule.onAllNodesWithText("4 h / period").onFirst().performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("setup_create").performScrollTo().performClick()

        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodes(hasTestTag("calendar_balance_card")).fetchSemanticsNodes().isNotEmpty()
        }
        val ledger = createdLedger()
        assertEquals(6.0, ledger.getDouble("annual_leave_accrual_hours"), 0.0001)
        assertEquals(4.0, ledger.getDouble("sick_leave_accrual_hours"), 0.0001)
    }

    @Test
    fun freshSixDefaultsCreditTheFinalPeriodWithoutAnActivationYear() {
        openSetupForm()
        composeRule.onNodeWithTag("setup_start_choice").performScrollTo().performClick()
        composeRule.onNodeWithText("Start-of-year balances").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("setup_review_action").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Review 2026 leave year").fetchSemanticsNodes().isNotEmpty()
        }
        // The annual-six rule note appears on the review.
        composeRule.onAllNodesWithText(
            "A 6-hour annual rate credits 10 hours in the last full pay period of the leave year.",
        ).onFirst().performScrollTo().assertIsDisplayed()
        dismissAnrDialogs()
        composeRule.onNodeWithTag("setup_create").performScrollTo().performClick()

        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodes(hasTestTag("calendar_balance_card")).fetchSemanticsNodes().isNotEmpty()
        }
        val files = createdFiles()
        // No activation year is written: the Android boundary applied the
        // credit directly.
        val config = JSONObject(files.getValue("config.json"))
        assertFalse(
            "the fresh config must not carry an activation year",
            config.optJSONObject("rules")?.optJSONObject("annual")?.has("standard_schedule_from_leave_year") == true,
        )
        val ledger = JSONObject(files.getValue("leave_years/2026.json"))
        val rows = ledger.getJSONArray("transactions")
        val finalAnnual = (0 until rows.length()).map { rows.getJSONObject(it) }.first {
            it.optString("category") == "annual" &&
                it.optString("source") == "auto_accrual" &&
                it.optString("date") == "2027-01-09"
        }
        assertEquals(10.0, finalAnnual.getDouble("hours"), 0.0001)
    }

    @Test
    fun customRatesShowAndSaveExactlyWithoutRounding() {
        openSetupForm()
        selectRate("annual", "custom")
        composeRule.onNodeWithTag("setup_annual_custom").performScrollTo().performTextClearance()
        composeRule.onNodeWithTag("setup_annual_custom").performScrollTo().performTextInput("5.25")
        selectRate("sick", "custom")
        composeRule.onNodeWithTag("setup_sick_custom").performScrollTo().performTextClearance()
        composeRule.onNodeWithTag("setup_sick_custom").performScrollTo().performTextInput("0")

        composeRule.onNodeWithTag("setup_start_choice").performScrollTo().performClick()
        composeRule.onNodeWithText("Start-of-year balances").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("setup_review_action").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Review 2026 leave year").fetchSemanticsNodes().isNotEmpty()
        }
        // The Custom values stay exact: 5.25 (21 quarter-hours, a creatable
        // non-preset fraction) is never rounded, and a zero rate is accepted.
        composeRule.onAllNodesWithText("5.25 h / period").onFirst().performScrollTo().assertIsDisplayed()
        composeRule.onAllNodesWithText("0 h / period").onFirst().performScrollTo().assertIsDisplayed()
        dismissAnrDialogs()
        composeRule.onNodeWithTag("setup_create").performScrollTo().performClick()

        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodes(hasTestTag("calendar_balance_card")).fetchSemanticsNodes().isNotEmpty()
        }
        val ledger = createdLedger()
        assertEquals(5.25, ledger.getDouble("annual_leave_accrual_hours"), 0.0001)
        assertEquals(0.0, ledger.getDouble("sick_leave_accrual_hours"), 0.0001)
    }

    @Test
    fun annualZeroAndSickFractionFlowThroughReview() {
        openSetupForm()
        selectRate("annual", "custom")
        composeRule.onNodeWithTag("setup_annual_custom").performScrollTo().performTextClearance()
        composeRule.onNodeWithTag("setup_annual_custom").performScrollTo().performTextInput("0")
        selectRate("sick", "custom")
        composeRule.onNodeWithTag("setup_sick_custom").performScrollTo().performTextClearance()
        composeRule.onNodeWithTag("setup_sick_custom").performScrollTo().performTextInput("3.5")

        composeRule.onNodeWithTag("setup_start_choice").performScrollTo().performClick()
        composeRule.onNodeWithText("Start-of-year balances").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("setup_review_action").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Review 2026 leave year").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onAllNodesWithText("3.5 h / period").onFirst().performScrollTo().assertIsDisplayed()
        dismissAnrDialogs()
        composeRule.onNodeWithTag("setup_create").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodes(hasTestTag("calendar_balance_card")).fetchSemanticsNodes().isNotEmpty()
        }
        val ledger = createdLedger()
        assertEquals(0.0, ledger.getDouble("annual_leave_accrual_hours"), 0.0001)
        assertEquals(3.5, ledger.getDouble("sick_leave_accrual_hours"), 0.0001)
    }

    @Test
    fun invalidCustomFieldShowsAnErrorAndBlocksReview() {
        openSetupForm()
        selectRate("annual", "custom")
        composeRule.onNodeWithTag("setup_annual_custom").performScrollTo().performTextClearance()
        composeRule.onNodeWithTag("setup_annual_custom").performScrollTo().performTextInput("six")
        composeRule.onNodeWithTag("setup_start_choice").performScrollTo().performClick()
        composeRule.onNodeWithText("Start-of-year balances").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("setup_review_action").performScrollTo().performClick()

        // The inline field error appears and the review never opens.
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Enter valid nonnegative hours per period.")
                .fetchSemanticsNodes().isNotEmpty()
        }
        assertTrue(
            "the invalid custom value must not reach the review",
            composeRule.onAllNodesWithText("Review 2026 leave year").fetchSemanticsNodes().isEmpty(),
        )

        // A hidden invalid Custom value never blocks a preset, and fixing the
        // Custom value reaches the review.
        selectRate("annual", "six")
        composeRule.onNodeWithTag("setup_review_action").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Review 2026 leave year").fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test
    fun savedNonPresetDefaultStaysCustomAndNeverBecomesSix() {
        // A saved 5.9999 annual default: the old formatter rounded it into
        // the six preset; the proposal now keeps it exactly in Custom. The
        // store needs a leave year for the config override to publish, so
        // the Calendar fixture is imported first and only the saved annual
        // default is changed (every other config key is preserved). A
        // seeded store opens the Calendar, never the first-use Welcome, so
        // the successor setup is reached through the uncovered-date path
        // (the SetupResumeTest pattern). Planner ruling (2027-01-02): the
        // 5.9999 expectation is display/proposal-only — Custom stays Custom
        // with the exact saved text and never maps to the Six preset. It is
        // not a creatable review value (the core's quarter-hour increment
        // rule correctly rejects it); the creatable non-preset fraction is
        // covered by customRatesShowAndSaveExactlyWithoutRounding (5.25).
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        runBlocking {
            DeveloperFixture.importNamedAssets(
                InstrumentationRegistry.getInstrumentation().context,
                coordinator,
                CalendarDeveloperConfig.calendarFixtureAssets,
                "",
            )
        }
        runBlocking {
            val snapshot = (coordinator.open() as OpenResult.Ready).snapshot
            val fixtureConfig = JSONObject(snapshot.files.getValue("config.json"))
            fixtureConfig.getJSONObject("defaults").put("annual_leave_accrual_hours", 5.9999)
            val candidate = StoreCandidate(snapshot.files).put("config.json", fixtureConfig.toString())
            val published = coordinator.publish(candidate, expectedBase = snapshot.generationId, fingerprint = "non-preset-override")
            assertTrue("Expected publish, got $published", published is PublishResult.Published)
        }
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_balance_card").performClick()
        composeRule.onNodeWithText("Choose date").performClick()
        waitForPickerGrid()
        // Navigate the picker forward twelve months to January 2027.
        repeat(12) {
            composeRule.onNodeWithContentDescription("Next month").performClick()
        }
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("January 2027").fetchSemanticsNodes().isNotEmpty()
        }
        // The month grid loads asynchronously after the last month change.
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("balance_picker_day_2027-01-10"))
                .fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("balance_picker_day_2027-01-10").performScrollTo().performClick()
        composeRule.onNodeWithText("Show January 10").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Balance unavailable").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("balances_setup_action").performClick()
        // The adjacent successor is proposed with the saved defaults: 2027
        // starting January 10, and the saved 5.9999 stays in the Custom
        // field instead of rounding into the six preset.
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Set up leave year").fetchSemanticsNodes().isNotEmpty() &&
                composeRule.onAllNodesWithText("Jan 10, 2027").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("5.9999").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("setup_annual_rate").performScrollTo().assertIsDisplayed()
        // Display/proposal-only assertion (planner ruling 2027-01-02): the
        // exact saved text stays in the Custom field; it is never mapped to
        // the Six preset and is not driven to review/creation.
    }

    @Test
    fun customSixPointZeroConfirmsTheRuleAndSavesTheFinalCredit() {
        // I277-REV-04: typing exactly 6.0 under Custom sends the same six
        // tier as the preset (it cannot opt out of the final credit), the
        // review shows the 6 h / 10 h rule, and the created year stores the
        // ten-hour final period.
        openSetupForm()
        selectRate("annual", "custom")
        composeRule.onNodeWithTag("setup_annual_custom").performScrollTo().performTextClearance()
        composeRule.onNodeWithTag("setup_annual_custom").performScrollTo().performTextInput("6.0")
        composeRule.onNodeWithTag("setup_start_choice").performScrollTo().performClick()
        composeRule.onNodeWithText("Start-of-year balances").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("setup_review_action").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Review 2026 leave year").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onAllNodesWithText("6 h / period").onFirst().performScrollTo().assertIsDisplayed()
        composeRule.onAllNodesWithText(
            "A 6-hour annual rate credits 10 hours in the last full pay period of the leave year.",
        ).onFirst().performScrollTo().assertIsDisplayed()
        dismissAnrDialogs()
        composeRule.onNodeWithTag("setup_create").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodes(hasTestTag("calendar_balance_card")).fetchSemanticsNodes().isNotEmpty()
        }
        val ledger = createdLedger()
        assertEquals(6.0, ledger.getDouble("annual_leave_accrual_hours"), 0.0001)
        val rows = ledger.getJSONArray("transactions")
        val finalAnnual = (0 until rows.length()).map { rows.getJSONObject(it) }.first {
            it.optString("category") == "annual" &&
                it.optString("source") == "auto_accrual" &&
                it.optString("date") == "2027-01-09"
        }
        assertEquals(10.0, finalAnnual.getDouble("hours"), 0.0001)
    }

    @Test
    fun rateControlsExposeAccessibleSemantics() {
        // Supplemental semantics evidence for both categories (TalkBack
        // speech itself needs a speech-capable device): the anchors expose
        // the dropdown-list role and their category label, the menu items
        // expose the selected state, the Custom input carries the category
        // label and the specific semantic error, and the review lists both
        // rate rows (I277-REV-05).
        openSetupForm()
        val annualField = composeRule.onNodeWithTag("setup_annual_rate")
        annualField.performScrollTo().assertIsDisplayed()
        // The accessible name is the category label, not the generic units.
        assertEquals(
            Role.DropdownList,
            annualField.fetchSemanticsNode().config.getOrNull(SemanticsProperties.Role),
        )
        assertTrue(
            "the annual anchor must be named by its category",
            annualField.fetchSemanticsNode().config.getOrNull(SemanticsProperties.Text)
                ?.any { it.text == "Annual accrual" } == true,
        )
        val sickField = composeRule.onNodeWithTag("setup_sick_rate")
        sickField.performScrollTo().assertIsDisplayed()
        assertEquals(
            Role.DropdownList,
            sickField.fetchSemanticsNode().config.getOrNull(SemanticsProperties.Role),
        )
        assertTrue(
            "the sick anchor must be named by its category",
            sickField.fetchSemanticsNode().config.getOrNull(SemanticsProperties.Text)
                ?.any { it.text == "Sick accrual" } == true,
        )

        // The annual menu: all four choices, the selected one flagged on the
        // option's own node (the unmerged text child does not carry the
        // selected state, I277 device fix).
        annualField.performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Custom").fetchSemanticsNodes().isNotEmpty()
        }
        for (option in listOf("4 h", "6 h", "8 h", "Custom")) {
            assertTrue(
                "missing annual option $option",
                composeRule.onAllNodesWithText(option, useUnmergedTree = true)
                    .fetchSemanticsNodes().isNotEmpty(),
            )
        }
        assertEquals(
            "the suggested six must be the selected annual option",
            true,
            composeRule.onNodeWithTag("setup_annual_option_six", useUnmergedTree = true)
                .fetchSemanticsNode().config.getOrNull(SemanticsProperties.Selected),
        )
        // Choosing Custom exposes the labeled numeric input.
        composeRule.onNodeWithText("Custom").performClick()
        val customField = composeRule.onNodeWithTag("setup_annual_custom")
        customField.performScrollTo().assertIsDisplayed()
        assertTrue(
            "the Custom input must be named by its category",
            customField.fetchSemanticsNode().config.getOrNull(SemanticsProperties.Text)
                ?.any { it.text == "Annual accrual" } == true,
        )

        // An invalid value attaches the specific error to the control.
        customField.performTextClearance()
        customField.performTextInput("six")
        composeRule.onNodeWithTag("setup_start_choice").performScrollTo().performClick()
        composeRule.onNodeWithText("Start-of-year balances").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("setup_review_action").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Enter valid nonnegative hours per period.")
                .fetchSemanticsNodes().isNotEmpty()
        }
        assertEquals(
            "Enter valid nonnegative hours per period.",
            composeRule.onNodeWithTag("setup_annual_custom")
                .fetchSemanticsNode().config.getOrNull(SemanticsProperties.Error),
        )

        // The sick menu: 4 h and Custom, the suggested four selected.
        composeRule.onNodeWithTag("setup_sick_rate").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Custom").fetchSemanticsNodes().isNotEmpty()
        }
        assertEquals(
            "the suggested four must be the selected sick option",
            true,
            composeRule.onNodeWithTag("setup_sick_option_four", useUnmergedTree = true)
                .fetchSemanticsNode().config.getOrNull(SemanticsProperties.Selected),
        )
        pressBack()

        // Fix the annual value and reach the review: both rate rows exist.
        composeRule.onNodeWithTag("setup_annual_rate").performScrollTo().performClick()
        composeRule.onNodeWithText("6 h").performClick()
        composeRule.onNodeWithTag("setup_review_action").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Review 2026 leave year").fetchSemanticsNodes().isNotEmpty()
        }
        assertTrue(
            "the reviewed annual rate is missing from the tree",
            composeRule.onAllNodesWithText("6 h / period").fetchSemanticsNodes().isNotEmpty(),
        )
        assertTrue(
            "the reviewed sick rate is missing from the tree",
            composeRule.onAllNodesWithText("4 h / period").fetchSemanticsNodes().isNotEmpty(),
        )
    }
}
