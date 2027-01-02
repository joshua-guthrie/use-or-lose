package com.westmouthbay.useorlose.calendar

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.platform.UriHandler
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performFirstLinkClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextClearance
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.text.LinkAnnotation
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreBridge
import com.westmouthbay.useorlose.core.TimeSource
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import com.westmouthbay.useorlose.ui.UseOrLoseApp
import com.westmouthbay.useorlose.ui.theme.UseOrLoseTheme
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** The pinned OPM leave-year schedule destination from the I216 brief. */
private const val OPM_LEAVE_YEAR_EXPECTED_URL =
    "https://www.opm.gov/policy-data-oversight/pay-leave/leave-administration/fact-sheets/leave-year-beginning-and-ending-dates"

/** Records every URI the app hands to the platform URI handler. */
private class RecordingSetupUriHandler : UriHandler {
    val uris = mutableListOf<String>()
    override fun openUri(uri: String) {
        uris += uri
    }
}

/**
 * First-use setup from an empty store: the welcome, the manual creation,
 * cancellation, and the Today balance choice with the T-YEAR-TODAY-01
 * arithmetic read back through the real bridge.
 */
class SetupFlowTest : CalendarUiTestBase() {

    override val importFixtureStore: Boolean = false

    private fun fillField(tag: String, text: String) {
        composeRule.onNodeWithTag(tag).performScrollTo().performTextClearance()
        composeRule.onNodeWithTag(tag).performTextInput(text)
    }

    private fun waitForWelcome() {
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Welcome to Use or Lose").fetchSemanticsNodes().isNotEmpty()
        }
    }

    /** The harness content with a recording URI handler (issue #216 links). */
    private fun setAppContentWithUriHandler(handler: UriHandler) {
        dismissAnrDialogs()
        composeRule.setContent {
            UseOrLoseTheme {
                CompositionLocalProvider(LocalUriHandler provides handler) {
                    UseOrLoseApp(dependencies)
                }
            }
        }
    }

    @Test
    fun opmGuidanceLinkOpensThePinnedSchedulePageAndLeavesSetupIntact() {
        val opened = RecordingSetupUriHandler()
        setAppContentWithUriHandler(opened)
        waitForWelcome()
        composeRule.onNodeWithTag("welcome_setup").performClick()
        // The interactive form appears once the defaults load lands.
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Jan 11, 2026").fetchSemanticsNodes().isNotEmpty()
        }
        // The method step and its prefilled schedule are captured BEFORE
        // the link is used, so the post-check proves the link changed
        // nothing.
        composeRule.onNodeWithTag("setup_start_choice").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithText("Jan 11, 2026").performScrollTo().assertIsDisplayed()
        val payPeriodsBefore = selectedPayPeriodCount()
        // The whole label is one annotated link span; activating it through
        // the real link semantics hands exactly the pinned OPM schedule URL
        // to the platform URI handler.
        composeRule.onNodeWithTag("setup_opm_guidance_link")
            .performFirstLinkClick {
                (it.item as? LinkAnnotation.Url)?.url == OPM_LEAVE_YEAR_EXPECTED_URL
            }
        assertEquals(listOf(OPM_LEAVE_YEAR_EXPECTED_URL), opened.uris)
        // Nothing changed: the method step, the prefilled start date and
        // the selected pay-period count are all intact after the link
        // opened, and Cancel still returns to the Welcome screen.
        composeRule.onNodeWithTag("setup_start_choice").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("setup_start_date").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithText("Jan 11, 2026").performScrollTo().assertIsDisplayed()
        assertEquals(payPeriodsBefore, selectedPayPeriodCount())
        composeRule.onNodeWithText("Cancel").performScrollTo().performClick()
        composeRule.onNodeWithText("Welcome to Use or Lose").assertIsDisplayed()
    }

    /** The pay-period chip currently selected on the setup method step. */
    private fun selectedPayPeriodCount(): Int {
        val selected = listOf(26, 27).filter { count ->
            composeRule.onNodeWithText(count.toString()).fetchSemanticsNode()
                .config.getOrNull(SemanticsProperties.Selected) == true
        }
        assertTrue("expected exactly one selected pay-period chip, got $selected", selected.size == 1)
        return selected.single()
    }

    @Test
    fun welcomeOffersBothSetupAndRestore() {
        setAppContent()
        waitForWelcome()
        // T-DATA-RESTORE-02: the Welcome offers Set up leave year and
        // Restore backup side by side.
        composeRule.onNodeWithTag("welcome_setup").assertIsDisplayed()
        composeRule.onNodeWithTag("welcome_restore").assertIsDisplayed()
    }

    @Test
    fun firstUseWelcomeCreatesAManualYearAndOpensTheCalendar() {
        setAppContent()
        waitForWelcome()
        composeRule.onNodeWithTag("welcome_setup").performClick()
        composeRule.onNodeWithText("Set up leave year").assertIsDisplayed()
        // The fresh-store proposal loads through the creation bridge once
        // on the setup destination; wait for the standard schedule prefill.
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Jan 11, 2026").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("setup_start_date").performScrollTo().assertIsDisplayed()
        // The provenance note appears while the auto-detected defaults hold;
        // its wording depends on whether the live OPM fetch succeeded.
        composeRule.onNodeWithTag("setup_opm_note").assertIsDisplayed()
        composeRule.onNodeWithTag("setup_start_choice").performScrollTo().performClick()
        composeRule.onNodeWithText("Start-of-year balances").performScrollTo().assertIsDisplayed()
        fillField("setup_opening_annual", "100")
        fillField("setup_opening_sick", "20")
        composeRule.onNodeWithTag("setup_review_action").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Review 2026 leave year").fetchSemanticsNodes().isNotEmpty()
        }
        // A20: the review rows keep their full category labels and hours.
        composeRule.onAllNodesWithText("Annual leave").onFirst()
            .assertTextFits("Annual leave", maxLines = 1)
        composeRule.exactTextNode("100.00 h").assertTextFits("100.00 h", maxLines = 1)
        dismissAnrDialogs()
        composeRule.onNodeWithTag("setup_create").performScrollTo().performClick()
        // The Calendar opens on the new year with the entered openings; the
        // same hour texts appear on the review screen, so wait for the card
        // and its loaded values together.
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodes(hasTestTag("calendar_balance_card")).fetchSemanticsNodes().isNotEmpty() &&
                composeRule.onAllNodesWithText("100.00 h").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("20.00 h").assertIsDisplayed()
    }

    @Test
    fun cancelOnTheMethodStepWritesNothingAndReturns() {
        setAppContent()
        waitForWelcome()
        composeRule.onNodeWithTag("welcome_setup").performClick()
        // The interactive form appears once the defaults load lands.
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Cancel").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Cancel").performScrollTo().performClick()
        composeRule.onNodeWithText("Welcome to Use or Lose").assertIsDisplayed()
        // The store is still empty: reopening setup works.
        composeRule.onNodeWithTag("welcome_setup").performClick()
        composeRule.onNodeWithText("Set up leave year").assertIsDisplayed()
    }

    @Test
    fun todayChoiceCreatesTheYearWithTodayTargets() {
        // Freeze the local day to February 10, 2026 for the Today flow.
        dependencies = AppDependencies(
            bridge = CoreBridge(com.chaquo.python.Python.getInstance()),
            store = StoreCoordinator(
                StorePaths.forContext(
                    androidx.test.platform.app.InstrumentationRegistry.getInstrumentation()
                        .targetContext,
                ),
            ),
            timeSource = TimeSource.fixed("2026-02-10"),
            displaySettings = CalendarDisplaySettings(),
            appContext = androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext,
        )
        setAppContent()
        waitForWelcome()
        composeRule.onNodeWithTag("welcome_setup").performClick()
        // The OPM standard schedule is prefilled on a fresh store; wait for
        // the bridge-loaded proposal to land.
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Jan 11, 2026").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("setup_today_choice").performScrollTo().performClick()
        composeRule.onNodeWithText("Balances as of Today").performScrollTo().assertIsDisplayed()
        fillField("setup_today_annual", "80")
        fillField("setup_today_sick", "24")
        fillField("setup_today_credit", "2.25")
        composeRule.onNodeWithTag("setup_review_action").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Review 2026 leave year").fetchSemanticsNodes().isNotEmpty()
        }
        dismissAnrDialogs()
        composeRule.onNodeWithTag("setup_create").performScrollTo().performClick()
        // The Calendar balance card renders today's targets; the same hour
        // text also appears on the review screen, so wait for the card and
        // its loaded value together.
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodes(hasTestTag("calendar_balance_card")).fetchSemanticsNodes().isNotEmpty() &&
                composeRule.onAllNodesWithText("80.00 h").fetchSemanticsNodes().isNotEmpty()
        }
        // The next accrual posts: February 21 shows 86/28.
        composeRule.onNodeWithTag("calendar_balance_card").performClick()
        composeRule.onNodeWithText("Choose date").performClick()
        waitForPickerGrid("2026-02-01")
        composeRule.onNodeWithTag("balance_picker_day_2026-02-21").performScrollTo().performClick()
        composeRule.onNodeWithText("Show February 21").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("86.00 h").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("28.00 h").assertIsDisplayed()
    }
}

/**
 * The uncovered-date flow with the pinned fixture: January 10, 2027 lies
 * beyond the 2026 year, the unavailable panel offers setup, the adjacent
 * successor is proposed, and creating it resumes the balance lookup.
 */
class SetupResumeTest : CalendarUiTestBase() {

    @Test
    fun uncoveredDateOffersSetupAndResumesTheLookup() {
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
        // The adjacent successor is proposed: 2027 starting January 10.
        // The proposal loads through the creation bridge on the setup
        // destination; wait for the prefill before reviewing.
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Set up leave year").fetchSemanticsNodes().isNotEmpty() &&
                composeRule.onAllNodesWithText("Jan 10, 2027").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("setup_start_choice").performScrollTo().performClick()
        composeRule.onNodeWithText("Start-of-year balances").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("setup_review_action").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Review 2027 leave year").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("setup_create").performScrollTo().performClick()
        // The Calendar resumes the balance lookup for January 10, 2027 on
        // the created year (card header shows the committed cutoff; the
        // values render once the resumed read lands).
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Jan 10, 2027").fetchSemanticsNodes().isNotEmpty() &&
                composeRule.onAllNodesWithText("Annual").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Annual").assertIsDisplayed()
    }
}

/**
 * A scratch store with custom saved defaults (1.25 / 3.5 / 0.5): the year
 * form and the time-entry hint read them from the shared core, and neither
 * the setup flow nor the day editor writes the config back.
 */
class SetupDefaultsFlowTest : CalendarUiTestBase() {

    private val customConfig: String =
        "{\"schema_version\":1,\"defaults\":{\"annual_leave_accrual_hours\":1.25," +
            "\"sick_leave_accrual_hours\":3.5,\"time_increment_hours\":0.5}}"

    private fun overrideConfig() {
        val context = androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        val snapshot = (runBlocking { coordinator.open() } as OpenResult.Ready).snapshot
        val candidate = StoreCandidate()
        snapshot.files.forEach { (name, text) -> candidate.put(name, text) }
        candidate.put("config.json", customConfig)
        val published = runBlocking {
            coordinator.publish(candidate, expectedBase = snapshot.generationId, fingerprint = "defaults-override")
        }
        assertTrue("Expected publish, got $published", published is PublishResult.Published)
    }

    private fun storeConfigText(): String = storeState().second.getValue("config.json")

    /** The active generation id and the full file map (immutability oracle). */
    private fun storeState(): Pair<String, Map<String, String>> {
        val context = androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        val snapshot = (runBlocking { coordinator.open() } as OpenResult.Ready).snapshot
        return snapshot.generationId to snapshot.files
    }

    private fun assertStoreUnchanged(baseline: Pair<String, Map<String, String>>) {
        // Two fresh opens of the same seeded store (no reseeding): every
        // read must see the identical generation and bytes, proving the
        // app's reads never mutate the store (I219-REV-03 repeated reads).
        assertEquals("active generation changed", baseline, storeState())
        assertEquals("repeated read changed the active generation or bytes", baseline, storeState())
    }

    @Test
    fun yearFormUsesTheSavedDefaultsWithoutSavingTheConfig() {
        overrideConfig()
        val baseline = storeState()
        setAppContent()
        waitForBalanceCard()
        // Navigate the balance picker to the uncovered January 10, 2027.
        composeRule.onNodeWithTag("calendar_balance_card").performClick()
        composeRule.onNodeWithText("Choose date").performClick()
        waitForPickerGrid()
        repeat(12) {
            composeRule.onNodeWithContentDescription("Next month").performClick()
        }
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("January 2027").fetchSemanticsNodes().isNotEmpty()
        }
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
        // The successor proposal loads the saved defaults through the
        // shared core: annual 1.25 h and sick 3.5 h on the year form (the
        // lossless Custom values, never formatter-rounded).
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Set up leave year").fetchSemanticsNodes().isNotEmpty() &&
                composeRule.onAllNodesWithText("1.25").fetchSemanticsNodes().isNotEmpty() &&
                composeRule.onAllNodesWithText("3.5").fetchSemanticsNodes().isNotEmpty()
        }
        // Looking at the suggestion wrote nothing: the whole file map and
        // the active generation are unchanged.
        assertStoreUnchanged(baseline)
        // Cancel without creating anything: the store stays byte-identical.
        composeRule.onNodeWithText("Cancel").performScrollTo().performClick()
        assertStoreUnchanged(baseline)
        // Repeat the ACTUAL suggestion on the same seeded store: a second
        // entry performs a second shared-core lookup, which must return the
        // same defaults and write nothing (I219-REV-03).
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("balances_setup_action")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("balances_setup_action").performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Set up leave year").fetchSemanticsNodes().isNotEmpty() &&
                composeRule.onAllNodesWithText("1.25").fetchSemanticsNodes().isNotEmpty() &&
                composeRule.onAllNodesWithText("3.5").fetchSemanticsNodes().isNotEmpty()
        }
        assertStoreUnchanged(baseline)
        composeRule.onNodeWithText("Cancel").performScrollTo().performClick()
        assertStoreUnchanged(baseline)
        assertEquals(customConfig, storeConfigText())
    }
}

/**
 * The day editor's hour hint reads the saved increment from the shared
 * core: a scratch 0.5 h override shows on the form, and opening the editor
 * never writes the config back.
 */
class DayHintDefaultsFlowTest : CalendarUiTestBase() {

    override fun fixtureAssets(): List<String> = CalendarDeveloperConfig.editableFixtureAssets

    override fun assetPrefix(): String = CalendarDeveloperConfig.EDITABLE_FIXTURE_PREFIX

    override fun fixtureBalanceText(): String = "89.00 h"

    private val customConfig: String =
        "{\"schema_version\":1,\"defaults\":{\"annual_leave_accrual_hours\":1.25," +
            "\"sick_leave_accrual_hours\":3.5,\"time_increment_hours\":0.5}}"

    private fun overrideConfig() {
        val context = androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        val snapshot = (runBlocking { coordinator.open() } as OpenResult.Ready).snapshot
        val candidate = StoreCandidate()
        snapshot.files.forEach { (name, text) -> candidate.put(name, text) }
        candidate.put("config.json", customConfig)
        val published = runBlocking {
            coordinator.publish(candidate, expectedBase = snapshot.generationId, fingerprint = "hint-override")
        }
        assertTrue("Expected publish, got $published", published is PublishResult.Published)
    }

    private fun storeConfigText(): String = storeState().second.getValue("config.json")

    /** The active generation id and the full file map (immutability oracle). */
    private fun storeState(): Pair<String, Map<String, String>> {
        val context = androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        val snapshot = (runBlocking { coordinator.open() } as OpenResult.Ready).snapshot
        return snapshot.generationId to snapshot.files
    }

    private fun assertStoreUnchanged(baseline: Pair<String, Map<String, String>>) {
        // Two fresh opens of the same seeded store (no reseeding): every
        // read must see the identical generation and bytes, proving the
        // app's reads never mutate the store (I219-REV-03 repeated reads).
        assertEquals("active generation changed", baseline, storeState())
        assertEquals("repeated read changed the active generation or bytes", baseline, storeState())
    }

    @Test
    fun dayEditorHintUsesTheSavedIncrementWithoutSavingTheConfig() {
        overrideConfig()
        val baseline = storeState()
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_day_2026-01-16").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_edit_entry")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("day_edit_entry").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_edit_group")).fetchSemanticsNodes().isNotEmpty()
        }
        // The hour hint uses the saved 0.5 h increment from the shared core.
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Hours · 0.50 h increments").fetchSemanticsNodes().isNotEmpty()
        }
        // Loading the day options wrote nothing: the whole file map and the
        // active generation are unchanged.
        assertStoreUnchanged(baseline)
        // Back out without writing; the config stays byte-identical.
        composeRule.onNodeWithContentDescription("Back to Calendar").performClick()
        assertStoreUnchanged(baseline)
        // Repeat the ACTUAL day-options lookup on the same seeded store: a
        // second editor entry performs a second shared-core lookup, which
        // must resolve the same increment and write nothing (I219-REV-03).
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_edit_entry")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("day_edit_entry").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_edit_group")).fetchSemanticsNodes().isNotEmpty() &&
                composeRule.onAllNodesWithText("Hours · 0.50 h increments").fetchSemanticsNodes().isNotEmpty()
        }
        assertStoreUnchanged(baseline)
        composeRule.onNodeWithContentDescription("Back to Calendar").performClick()
        assertStoreUnchanged(baseline)
        assertEquals(customConfig, storeConfigText())
    }
}

/**
 * Consecutive setups in one activity: after a successful creation, the next
 * setup destination must start clean. The previous session's published state
 * (still in the activity-scoped model) must never complete or render for the
 * new entry — the destination-level I219-REV-01 regression.
 */
class ConsecutiveSetupFlowTest : CalendarUiTestBase() {

    override val importFixtureStore: Boolean = false

    private fun waitForWelcome() {
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Welcome to Use or Lose").fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test
    fun secondSetupAfterAPublishedYearStartsCleanAndShowsTheNewProposal() {
        setAppContent()
        waitForWelcome()
        // First creation: publish 2026 through the manual flow.
        composeRule.onNodeWithTag("welcome_setup").performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Jan 11, 2026").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("setup_start_choice").performScrollTo().performClick()
        composeRule.onNodeWithText("Start-of-year balances").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("setup_review_action").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Review 2026 leave year").fetchSemanticsNodes().isNotEmpty()
        }
        dismissAnrDialogs()
        composeRule.onNodeWithTag("setup_create").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodes(hasTestTag("calendar_balance_card")).fetchSemanticsNodes().isNotEmpty()
        }

        // Second entry: the uncovered 2027 date re-opens setup while the
        // previous session is still published in the shared view model.
        composeRule.onNodeWithTag("calendar_balance_card").performClick()
        composeRule.onNodeWithText("Choose date").performClick()
        waitForPickerGrid()
        repeat(12) {
            composeRule.onNodeWithContentDescription("Next month").performClick()
        }
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("January 2027").fetchSemanticsNodes().isNotEmpty()
        }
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
        // The new entry must show its own proposal (successor Jan 10, 2027),
        // never the previous session's review, and must not complete early
        // from the stale published flag (a premature completion would pop
        // this screen and the prefill could never appear).
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Set up leave year").fetchSemanticsNodes().isNotEmpty() &&
                composeRule.onAllNodesWithText("Jan 10, 2027").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("setup_start_choice").performScrollTo().performClick()
        composeRule.onNodeWithText("Start-of-year balances").performScrollTo().assertIsDisplayed()
        // Cancel the second flow: it pops back to the balance screen (this
        // setup entry was pushed from there), never to a completed flow.
        composeRule.onNodeWithContentDescription("Back to Calendar").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("balances_setup_action")).fetchSemanticsNodes().isNotEmpty()
        }
    }
}
