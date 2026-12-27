package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotSelected
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.isEnabled
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextClearance
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate

/**
 * T-CAL-DAY-01, T-CAL-DAY-02 and T-CAL-YEAR-02 on the device: the group
 * edit with the exact replaced IDs, the add-entry form with the stored
 * default status, and the editor resume after setup creates the containing
 * year. The Editable fixture starts Jan 16 at annual 89 h / sick 19 h.
 */
class DayEditFlowTest : CalendarUiTestBase() {

    override fun fixtureAssets(): List<String> = CalendarDeveloperConfig.editableFixtureAssets

    override fun assetPrefix(): String = CalendarDeveloperConfig.EDITABLE_FIXTURE_PREFIX

    override fun fixtureBalanceText(): String = "89.00 h"

    private fun openDay(date: LocalDate) {
        composeRule.onNodeWithTag("calendar_day_$date").performClick()
        // Add Leave is offered on every day; Edit Leave only appears once
        // the day has saved entries (issues #11/#12).
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_add_entry")).fetchSemanticsNodes().isNotEmpty()
        }
    }

    /** Open the edit form and wait until the group selector has rendered. */
    private fun openEditForm() {
        composeRule.onNodeWithTag("day_edit_entry").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_edit_group")).fetchSemanticsNodes().isNotEmpty()
        }
    }

    private fun waitForBalance(value: String) {
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText(value).fetchSemanticsNodes().isNotEmpty()
        }
    }

    /** The typed value of an OutlinedTextField, read from its EditableText. */
    private fun fieldText(tag: String): String =
        composeRule.onNode(hasTestTag(tag) and hasSetTextAction())
            .fetchSemanticsNode()
            .config[SemanticsProperties.EditableText]
            .text

    private fun generationId(): String = runBlocking {
        (dependencies.store.open() as OpenResult.Ready).snapshot.generationId
    }

    @Test
    fun addEntryOffersSickLeaveOnAnEmptyDayAndAnAnnualOnlyDay() {
        setAppContent()
        waitForBalance("89.00 h")
        val dates = listOf(LocalDate.parse("2026-01-18"), LocalDate.parse("2026-01-13"))
        for (date in dates) {
            openDay(date)
            composeRule.onNodeWithTag("day_add_entry").performClick()
            composeRule.waitUntil(timeoutMillis = 20_000) {
                composeRule.onAllNodes(hasTestTag("day_add_type") and isEnabled()).fetchSemanticsNodes().isNotEmpty()
            }
            composeRule.onNodeWithTag("day_add_type").performClick()
            composeRule.waitUntil(timeoutMillis = 20_000) {
                composeRule.onAllNodesWithText("Sick leave").fetchSemanticsNodes().isNotEmpty()
            }
            // Sick leave sits below the dropdown's visible fold on this
            // emulator; scroll it into view before the tap or the click
            // lands off-screen (pre-existing flake, not an issue #78 bug).
            composeRule.onNodeWithText("Sick leave").performScrollTo().performClick()
            var attempts = 0
            while (attempts < 3 && composeRule.onAllNodes(hasTestTag("day_add_submit")).fetchSemanticsNodes().isEmpty()) {
                attempts++
                composeRule.waitUntil(timeoutMillis = 20_000) {
                    composeRule.onAllNodes(hasTestTag("day_add_submit")).fetchSemanticsNodes().isNotEmpty() ||
                        composeRule.onAllNodes(hasTestTag("day_add_type")).fetchSemanticsNodes().isNotEmpty()
                }
                if (composeRule.onAllNodes(hasTestTag("day_add_submit")).fetchSemanticsNodes().isNotEmpty()) break
                composeRule.onNodeWithTag("day_add_type").performClick()
                composeRule.waitUntil(timeoutMillis = 20_000) {
                    composeRule.onAllNodesWithText("Sick leave").fetchSemanticsNodes().isNotEmpty()
                }
                composeRule.onNodeWithText("Sick leave").performScrollTo().performClick()
            }
            composeRule.waitUntil(timeoutMillis = 60_000) {
                composeRule.onAllNodes(hasTestTag("day_add_submit")).fetchSemanticsNodes().isNotEmpty()
            }
            composeRule.onNodeWithTag("day_add_hours").performTextInput("1")
            composeRule.onNodeWithTag("day_add_submit").performScrollTo().performClick()
            composeRule.waitUntil(timeoutMillis = 20_000) {
                composeRule.onAllNodes(hasTestTag("day_edit_save")).fetchSemanticsNodes().isNotEmpty()
            }
            composeRule.onNodeWithTag("day_edit_save").performScrollTo().performClick()
            composeRule.waitUntil(timeoutMillis = 20_000) {
                composeRule.onAllNodes(hasTestTag("calendar_day_$date")).fetchSemanticsNodes().isNotEmpty()
            }
        }
        val files = runBlocking { (dependencies.store.open() as OpenResult.Ready).snapshot.files }
        val rows = JSONObject(files.getValue("leave_years/2026.json")).getJSONArray("transactions")
        for (date in dates) {
            val added = (0 until rows.length()).map { rows.getJSONObject(it) }.single {
                it.getString("date") == date.toString() && it.getString("category") == "sick"
            }
            assertEquals("used", added.getString("direction"))
            assertEquals("planned", added.getString("status"))
            assertEquals(1.0, added.getDouble("hours"), 0.001)
        }
    }

    @Test
    fun addEntryShowsBothDirectionsDefaultsToUseAndKeepsSingleSelect() {
        setAppContent()
        waitForBalance("89.00 h")
        openDay(LocalDate.parse("2026-01-22"))
        composeRule.onNodeWithTag("day_add_entry").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_add_type") and isEnabled()).fetchSemanticsNodes().isNotEmpty()
        }

        // Issue #90: no category yet means no direction UI at all — no
        // heading, no prompt, no radios — so the user steps through the
        // category pick first.
        composeRule.onNodeWithTag("day_add_direction").assertDoesNotExist()
        composeRule.onNodeWithText("Direction").assertDoesNotExist()
        composeRule.onNodeWithText("Choose a direction").assertDoesNotExist()

        composeRule.onNodeWithTag("day_add_type").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Annual leave").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Annual leave").performClick()

        // Both options are on screen at once with no dropdown to open, and
        // Use is the default (issue #78).
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_add_direction_used")).fetchSemanticsNodes().isNotEmpty() &&
                composeRule.onAllNodes(hasTestTag("day_add_direction_earned")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("day_add_direction_used").assertIsDisplayed()
        composeRule.onNodeWithTag("day_add_direction_earned").assertIsDisplayed()
        composeRule.onNodeWithTag("day_add_direction_used").assertIsSelected()
        composeRule.onNodeWithTag("day_add_direction_earned").assertIsNotSelected()

        // Single select: Earn replaces Use, then Use replaces Earn.
        composeRule.onNodeWithTag("day_add_direction_earned").performClick()
        composeRule.onNodeWithTag("day_add_direction_earned").assertIsSelected()
        composeRule.onNodeWithTag("day_add_direction_used").assertIsNotSelected()
        composeRule.onNodeWithTag("day_add_direction_used").performClick()
        composeRule.onNodeWithTag("day_add_direction_used").assertIsSelected()
        composeRule.onNodeWithTag("day_add_direction_earned").assertIsNotSelected()

        // The chosen Use direction reaches the saved ledger entry.
        composeRule.onNodeWithTag("day_add_hours").performTextInput("1")
        composeRule.onNodeWithTag("day_add_submit").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_edit_save")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("day_edit_save").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("calendar_day_2026-01-22")).fetchSemanticsNodes().isNotEmpty()
        }
        val files = runBlocking { (dependencies.store.open() as OpenResult.Ready).snapshot.files }
        val rows = JSONObject(files.getValue("leave_years/2026.json")).getJSONArray("transactions")
        // The fixture already carries an annual 4.0 h row on Jan 22; the
        // saved entry is the only 1.0 h annual row for that date.
        val added = (0 until rows.length()).map { rows.getJSONObject(it) }.single {
            it.getString("date") == "2026-01-22" && it.getString("category") == "annual" &&
                it.getDouble("hours") == 1.0
        }
        assertEquals("used", added.getString("direction"))
        assertEquals(1.0, added.getDouble("hours"), 0.001)
    }

    @Test
    fun addEntrySkipsTheDirectionSelectorForUseOnlyCategoriesAndSavesUse() {
        setAppContent()
        waitForBalance("89.00 h")
        openDay(LocalDate.parse("2026-01-24"))
        composeRule.onNodeWithTag("day_add_entry").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_add_type") and isEnabled()).fetchSemanticsNodes().isNotEmpty()
        }

        // No category picked yet: the whole Direction section is absent,
        // so the user steps through the category first (issue #90).
        composeRule.onNodeWithTag("day_add_direction").assertDoesNotExist()
        composeRule.onNodeWithText("Direction").assertDoesNotExist()
        composeRule.onNodeWithText("Choose a direction").assertDoesNotExist()

        // Holiday is use-only per the registry: picking it never shows a
        // direction selector (no heading, no radios).
        composeRule.onNodeWithTag("day_add_type").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Holiday").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Holiday").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_add_submit")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("day_add_direction").assertDoesNotExist()
        composeRule.onNodeWithTag("day_add_direction_used").assertDoesNotExist()
        composeRule.onNodeWithTag("day_add_direction_earned").assertDoesNotExist()
        composeRule.onNodeWithText("Direction").assertDoesNotExist()

        // The hidden direction still reaches the saved ledger row as Use.
        composeRule.onNodeWithTag("day_add_hours").performTextInput("8")
        composeRule.onNodeWithTag("day_add_submit").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_edit_save")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("day_edit_save").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("calendar_day_2026-01-24")).fetchSemanticsNodes().isNotEmpty()
        }
        val files = runBlocking { (dependencies.store.open() as OpenResult.Ready).snapshot.files }
        val rows = JSONObject(files.getValue("leave_years/2026.json")).getJSONArray("transactions")
        val added = (0 until rows.length()).map { rows.getJSONObject(it) }.single {
            it.getString("date") == "2026-01-24" && it.getString("category") == "holiday"
        }
        assertEquals("used", added.getString("direction"))
        assertEquals(8.0, added.getDouble("hours"), 0.001)
    }

    @Test
    fun addEntryOvertimeSavesWorked() {
        setAppContent()
        waitForBalance("89.00 h")
        openDay(LocalDate.parse("2026-01-24"))
        composeRule.onNodeWithTag("day_add_entry").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_add_type") and isEnabled()).fetchSemanticsNodes().isNotEmpty()
        }

        // Overtime is usage-tracking, so no direction selector appears, but
        // the hidden direction is "worked" (issue #60), not "used".
        composeRule.onNodeWithTag("day_add_type").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Overtime").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Overtime").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_add_submit")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("day_add_direction").assertDoesNotExist()
        composeRule.onNodeWithTag("day_add_direction_used").assertDoesNotExist()
        composeRule.onNodeWithTag("day_add_direction_earned").assertDoesNotExist()

        composeRule.onNodeWithTag("day_add_hours").performTextInput("8")
        composeRule.onNodeWithTag("day_add_submit").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_edit_save")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("day_edit_save").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("calendar_day_2026-01-24")).fetchSemanticsNodes().isNotEmpty()
        }
        val files = runBlocking { (dependencies.store.open() as OpenResult.Ready).snapshot.files }
        val rows = JSONObject(files.getValue("leave_years/2026.json")).getJSONArray("transactions")
        val added = (0 until rows.length()).map { rows.getJSONObject(it) }.single {
            it.getString("date") == "2026-01-24" && it.getString("category") == "overtime"
        }
        assertEquals("worked", added.getString("direction"))
        assertEquals(8.0, added.getDouble("hours"), 0.001)
    }

    @Test
    fun editDayReplacesOnlyTheReviewedGroupAndSaves() {
        setAppContent()
        waitForBalance("89.00 h")
        openDay(LocalDate.parse("2026-01-16"))

        openEditForm()
        composeRule.onNodeWithTag("day_edit_group").performClick()
        composeRule.onNodeWithText("Annual leave · Use").performClick()
        composeRule.onNodeWithTag("day_edit_hours").performTextClearance()
        composeRule.onNodeWithTag("day_edit_hours").performTextInput("3.5")
        composeRule.onNodeWithTag("day_edit_comment").performTextInput("Appointment \"quoted\" 'x'")
        composeRule.onNodeWithTag("day_edit_review").performScrollTo().performClick()

        // The review shows the group replacement without any visible id.
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Replace 2 entries.", substring = true)
                .fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("3.00 h → 3.50 h", substring = true).performScrollTo().assertIsDisplayed()

        composeRule.onNodeWithTag("day_edit_save").performScrollTo().performClick()

        // Back on the Calendar, the balance reflects the saved edit.
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("88.50 h").fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test
    fun addedCommentShowsOnTheDayScreenAndTheEditForm() {
        setAppContent()
        waitForBalance("89.00 h")
        val date = LocalDate.parse("2026-01-18")
        openDay(date)
        composeRule.onNodeWithTag("day_add_entry").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_add_type") and isEnabled()).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("day_add_type").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Sick leave").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Sick leave").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 60_000) {
            composeRule.onAllNodes(hasTestTag("day_add_submit")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("day_add_hours").performTextInput("1")
        composeRule.onNodeWithTag("day_add_comment").performTextInput("Dental appointment")
        composeRule.onNodeWithTag("day_add_submit").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_edit_save")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("day_edit_save").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("calendar_day_$date")).fetchSemanticsNodes().isNotEmpty()
        }

        // Issue #100: the day screen shows the stored comment under the
        // new leave instance.
        openDay(date)
        composeRule.onNodeWithText("Comment: Dental appointment").performScrollTo().assertIsDisplayed()
        capture("I100-day-screen-added-comment")

        // The edit form lists every instance with its comment too.
        openEditForm()
        composeRule.onNodeWithText("Comment: Dental appointment").performScrollTo().assertIsDisplayed()
        capture("I100-edit-form-untouched-comment")

        // And the comment is the stored transaction description.
        val files = runBlocking { (dependencies.store.open() as OpenResult.Ready).snapshot.files }
        val rows = JSONObject(files.getValue("leave_years/2026.json")).getJSONArray("transactions")
        val added = (0 until rows.length()).map { rows.getJSONObject(it) }.single {
            it.getString("date") == date.toString() && it.getString("category") == "sick"
        }
        assertEquals("Dental appointment", added.getString("description"))
    }

    @Test
    fun mixedReviewShowsDescriptiveRowsAndOpensChosenCorrection() {
        setAppContent()
        waitForBalance("89.00 h")
        // A test-only generation: give one of the two annual-use rows a
        // different comment and add same-day protected activity.
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        runBlocking {
            val snapshot = (coordinator.open() as OpenResult.Ready).snapshot
            val ledger = JSONObject(snapshot.files.getValue("leave_years/2026.json"))
            val rows = ledger.getJSONArray("transactions")
            for (index in 0 until rows.length()) {
                val row = rows.getJSONObject(index)
                if (row.getString("id") == "20260116-002") {
                    row.put("description", "Payroll fix")
                }
            }
            rows.put(
                JSONObject()
                    .put("id", "20260116-090").put("date", "2026-01-16").put("category", "annual")
                    .put("direction", "used").put("hours", 4.0).put("description", "")
                    .put("status", "approved").put("source", "manual").put("void", true),
            )
            rows.put(
                JSONObject()
                    .put("id", "20260116-091").put("date", "2026-01-16").put("category", "annual")
                    .put("direction", "earned").put("hours", 6.0).put("description", "Accrual")
                    .put("status", "reconciled").put("source", "auto_accrual"),
            )
            val candidate = com.westmouthbay.useorlose.storage.StoreCandidate(snapshot.files)
                .put("leave_years/2026.json", ledger.toString())
            val published = coordinator.publish(candidate, snapshot.generationId, "mixed-fixture")
            assertTrue(published is com.westmouthbay.useorlose.storage.PublishResult.Published)
        }

        openDay(LocalDate.parse("2026-01-16"))
        openEditForm()
        composeRule.onNodeWithTag("day_edit_group").performClick()
        composeRule.onNodeWithText("Annual leave · Use").performClick()
        composeRule.onNodeWithTag("day_edit_hours").performTextClearance()
        composeRule.onNodeWithTag("day_edit_hours").performTextInput("3.5")
        composeRule.onNodeWithTag("day_edit_review").performScrollTo().performClick()

        // The mixed review describes each entry and never renders an id.
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("These entries cannot be combined", substring = true)
                .fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("day_mixed_row_20260116-001").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("day_mixed_row_20260116-002").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithText("Comment: Payroll fix").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithText("20260116", substring = true).assertDoesNotExist()

        // The protected section separates the void row and the generated
        // accrual; only the generated row links to its workflow.
        composeRule.onNodeWithText("Not part of this change").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("day_mixed_origin_20260116-091").performScrollTo().assertIsDisplayed()

        // The per-row action opens the individual correction form.
        composeRule.onNodeWithTag("day_mixed_correct_20260116-002").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("history_save_correction")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("history_corrected_hours").assertIsDisplayed()

        // Back to day review returns to the intact mixed review and draft.
        composeRule.onNodeWithTag("history_back_details").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_mixed_row_20260116-001")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Back to draft").performScrollTo().performClick()
        composeRule.onNodeWithTag("day_edit_hours").assertIsDisplayed()
    }

    @Test
    fun backFromReviewPreservesTheDraft() {
        setAppContent()
        waitForBalance("89.00 h")
        openDay(LocalDate.parse("2026-01-16"))
        openEditForm()
        composeRule.onNodeWithTag("day_edit_group").performClick()
        composeRule.onNodeWithText("Annual leave · Use").performClick()
        composeRule.onNodeWithTag("day_edit_hours").performTextClearance()
        composeRule.onNodeWithTag("day_edit_hours").performTextInput("3.5")
        composeRule.onNodeWithTag("day_edit_comment").performTextInput("Draft comment")
        composeRule.onNodeWithTag("day_edit_review").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Replace 2 entries.", substring = true)
                .fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Back to draft").performScrollTo().performClick()

        // The draft values survive the back navigation.
        composeRule.onNodeWithText("Draft comment").assertIsDisplayed()
        composeRule.onNodeWithTag("day_edit_hours").assertIsDisplayed()
    }

    @ColumnSanity
    @Test
    fun reviewCommentRowKeepsLabelAndCommentIntact() {
        // Seed one annual entry on an otherwise empty day (January 21 has no
        // fixture rows) BEFORE the app content loads, so the cached month
        // view carries it and the edit form targets a single entry
        // (EditPreview.Day) whose review renders the weighted comment row.
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val coordinator = StoreCoordinator(StorePaths.forContext(context))
        runBlocking {
            val snapshot = (coordinator.open() as OpenResult.Ready).snapshot
            val ledger = JSONObject(snapshot.files.getValue("leave_years/2026.json"))
            ledger.getJSONArray("transactions").put(
                JSONObject()
                    .put("id", "20260121-col-sanity").put("date", "2026-01-21").put("category", "annual")
                    .put("direction", "used").put("hours", 2.0).put("description", "")
                    .put("status", "approved").put("source", "manual").put("void", false),
            )
            val candidate = com.westmouthbay.useorlose.storage.StoreCandidate(snapshot.files)
                .put("leave_years/2026.json", ledger.toString())
            val published = coordinator.publish(candidate, snapshot.generationId, "single-entry-seed")
            assertTrue("seeding the single-entry day failed: $published", published is com.westmouthbay.useorlose.storage.PublishResult.Published)
        }
        setAppContent()
        waitForBalance("89.00 h")
        openDay(LocalDate.parse("2026-01-21"))
        openEditForm()
        composeRule.onNodeWithTag("day_edit_group").performClick()
        composeRule.onNodeWithText("Annual leave \u00b7 Use").performClick()
        composeRule.onNodeWithTag("day_edit_hours").performTextClearance()
        composeRule.onNodeWithTag("day_edit_hours").performTextInput("3.5")
        composeRule.onNodeWithTag("day_edit_comment").performTextInput(
            "Confirm the appointment and the time already entered for this day.",
        )
        composeRule.onNodeWithTag("day_edit_review").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Review day changes").fetchSemanticsNodes().isNotEmpty()
        }
        val comment = "Confirm the appointment and the time already entered for this day."
        composeRule.exactTextNode("Comment").assertTextFits("Comment", maxLines = 1)
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText(comment).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.exactTextNode(comment).assertTextFits(comment, maxLines = 6)
        assertCellsDoNotOverlap(
            composeRule.exactTextNode("Comment"),
            composeRule.exactTextNode(comment),
            "day review comment row",
        )
    }

    @Test
    fun cancelAddLeaveDiscardsTheDraftAndReturnsToTheDayScreen() {
        setAppContent()
        waitForBalance("89.00 h")
        val date = LocalDate.parse("2026-01-22")
        val generationBefore = generationId()
        openDay(date)
        composeRule.onNodeWithTag("day_add_entry").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_add_type") and isEnabled()).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("day_add_type").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Annual leave").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Annual leave").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_add_direction_used")).fetchSemanticsNodes().isNotEmpty()
        }
        // A non-default direction plus typed values, so the discard is provable.
        composeRule.onNodeWithTag("day_add_direction_earned").performClick()
        composeRule.onNodeWithTag("day_add_hours").performTextInput("4")
        composeRule.onNodeWithTag("day_add_comment").performTextInput("Should be discarded")
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_add_submit")).fetchSemanticsNodes().isNotEmpty()
        }
        capture("I119-add-cancel-form-filled")

        // Issue #119: Cancel discards the draft and pops back to the day.
        composeRule.onNodeWithTag("day_add_cancel").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_add_entry")).fetchSemanticsNodes().isNotEmpty() &&
                composeRule.onAllNodes(hasTestTag("day_add_cancel")).fetchSemanticsNodes().isEmpty()
        }
        composeRule.onNodeWithTag("day_add_entry").assertIsDisplayed()
        capture("I119-day-screen-after-add-cancel")

        // Reopen the form: it is back to defaults — no category, no
        // direction selector, and empty hours and comment.
        composeRule.onNodeWithTag("day_add_entry").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_add_type") and isEnabled()).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Choose a leave category").assertIsDisplayed()
        composeRule.onNodeWithTag("day_add_direction").assertDoesNotExist()
        assertEquals("", fieldText("day_add_hours"))
        assertEquals("", fieldText("day_add_comment"))
        capture("I119-add-form-reopened-defaults")

        // Nothing was saved: the store generation is unchanged.
        assertEquals(generationBefore, generationId())
    }

    @Test
    fun cancelEditLeaveDiscardsTheDraftAndReturnsToTheDayScreen() {
        setAppContent()
        waitForBalance("89.00 h")
        val generationBefore = generationId()
        openDay(LocalDate.parse("2026-01-16"))
        openEditForm()
        composeRule.onNodeWithTag("day_edit_group").performClick()
        composeRule.onNodeWithText("Annual leave · Use").performClick()
        composeRule.onNodeWithTag("day_edit_hours").performTextClearance()
        composeRule.onNodeWithTag("day_edit_hours").performTextInput("9")
        composeRule.onNodeWithTag("day_edit_comment").performTextInput("Discard me")
        capture("I119-edit-cancel-form-filled")

        // The Edit form's Cancel goes through the same path: discard and
        // pop back to the day screen.
        composeRule.onNodeWithTag("day_edit_cancel").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_edit_entry")).fetchSemanticsNodes().isNotEmpty() &&
                composeRule.onAllNodes(hasTestTag("day_edit_cancel")).fetchSemanticsNodes().isEmpty()
        }
        composeRule.onNodeWithTag("day_edit_entry").assertIsDisplayed()
        capture("I119-day-screen-after-edit-cancel")

        // The form reopens at defaults: the group chooser asks again and
        // the fields are empty.
        openEditForm()
        composeRule.onNodeWithText("Choose a leave category and direction").assertIsDisplayed()
        assertEquals("", fieldText("day_edit_hours"))
        assertEquals("", fieldText("day_edit_comment"))
        capture("I119-edit-form-reopened-defaults")

        // Nothing was saved: the store generation is unchanged.
        assertEquals(generationBefore, generationId())
    }

    @Test
    fun uncoveredMonthOffersSetupAndThenOpensTheEditor() {
        setAppContent()
        waitForBalance("89.00 h")
        // Browse to February 2027 through the month picker.
        composeRule.onNodeWithTag("calendar_month_selector").performClick()
        composeRule.onNodeWithText("2026").performClick()
        composeRule.onNodeWithText("2027").performClick()
        composeRule.onNodeWithText("February").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("February 2027").fetchSemanticsNodes().isNotEmpty()
        }
        // The uncovered month does not render dates: it asks to create the
        // leave year first (holidays and accruals need the year file).
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("month_setup_action")).fetchSemanticsNodes().isNotEmpty()
        }
        // Cancel once: nothing is created and the prompt remains available.
        composeRule.onNodeWithTag("month_setup_action").performClick()
        // The form appears once the defaults load lands (the loading state
        // shows only the title before that); wait for the interactive form.
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Set up leave year").fetchSemanticsNodes().isNotEmpty() &&
                composeRule.onAllNodesWithText("Cancel").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Cancel").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("month_setup_action")).fetchSemanticsNodes().isNotEmpty()
        }
        // A separate attempt creates the containing year.
        composeRule.onNodeWithTag("month_setup_action").performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodes(hasTestTag("setup_start_choice")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("setup_start_choice").performScrollTo().performClick()
        composeRule.onNodeWithText("Start-of-year balances").assertIsDisplayed()
        composeRule.onNodeWithTag("setup_review_action").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Review 2027 leave year").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("setup_create").performScrollTo().performClick()

        // The calendar returns to February 2027, now populated, and the
        // day editor opens for Feb 1.
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodes(hasTestTag("calendar_day_2027-02-01")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("calendar_day_2027-02-01").performClick()
        // A fresh day has no saved leave, so only Add Leave is offered; the
        // editor opens through the add path (issues #11/#12).
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_add_entry")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("day_add_entry").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_add_type")).fetchSemanticsNodes().isNotEmpty() &&
                composeRule.onAllNodesWithText("Add Leave").fetchSemanticsNodes().isNotEmpty()
        }
    }
}

/**
 * Evidence captures for the I08 editor screens, rendered from the pinned
 * Editable fixture, for the image-agent mockup comparison.
 */
class DayEditVisualCaptureTest : CalendarUiTestBase() {

    override fun fixtureAssets(): List<String> = CalendarDeveloperConfig.editableFixtureAssets

    override fun assetPrefix(): String = CalendarDeveloperConfig.EDITABLE_FIXTURE_PREFIX

    override fun fixtureBalanceText(): String = "89.00 h"

    @OptIn(androidx.compose.ui.test.ExperimentalTestApi::class)
    @Test
    fun captureDayEditScreens() {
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
        composeRule.onNodeWithTag("day_edit_group").performClick()
        composeRule.onNodeWithText("Annual leave · Use").performClick()
        composeRule.onNodeWithTag("day_edit_hours").performTextClearance()
        composeRule.onNodeWithTag("day_edit_hours").performTextInput("3.5")
        composeRule.onNodeWithTag("day_edit_comment").performTextInput("Appointment")
        composeRule.waitForIdle()
        composeRule.mainClock.advanceTimeBy(500)
        composeRule.onNodeWithTag("day_edit_review").performScrollTo()
        composeRule.mainClock.advanceTimeBy(300)
        capture("day-edit")
        composeRule.onNodeWithTag("day_edit_review").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 30_000) {
            composeRule.onAllNodesWithText("Replace 2 entries.", substring = true)
                .fetchSemanticsNodes().isNotEmpty()
        }
        capture("day-save-review")
    }

    @OptIn(androidx.compose.ui.test.ExperimentalTestApi::class)
    @Test
    fun captureDayAddEntry() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_day_2026-01-22").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_add_entry")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("day_add_entry").performClick()
        // Issue #90: before a category is picked the form shows only the
        // Leave Category card — no Direction heading, prompt or radios.
        composeRule.onAllNodesWithText("Choose a leave category").onFirst().assertIsDisplayed()
        composeRule.onNodeWithTag("day_add_direction").assertDoesNotExist()
        composeRule.waitForIdle()
        composeRule.mainClock.advanceTimeBy(300)
        capture("day-add-entry-fresh")
        composeRule.onNodeWithTag("day_add_type").performClick()
        composeRule.onNodeWithText("Annual leave").performClick()
        // The direction radio row replaces the dropdown: both options at
        // once with Use selected (issue #78 evidence capture).
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_add_direction_used")).fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.mainClock.advanceTimeBy(300)
        capture("day-add-entry-direction")
        composeRule.onNodeWithTag("day_add_hours").performTextClearance()
        composeRule.onNodeWithTag("day_add_hours").performTextInput("1")
        composeRule.onNodeWithTag("day_add_comment").performTextInput("Follow-up")
        composeRule.waitForIdle()
        composeRule.onNodeWithTag("day_add_submit").performScrollTo()
        composeRule.mainClock.advanceTimeBy(300)
        capture("day-add-entry")
        // A use-only category (Holiday) removes the whole Direction
        // section; the filled form records Use without any selector
        // (issue #90 evidence capture).
        composeRule.onNodeWithTag("day_add_type").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Holiday").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Holiday").performScrollTo().performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodes(hasTestTag("day_add_direction_used")).fetchSemanticsNodes().isEmpty()
        }
        composeRule.mainClock.advanceTimeBy(300)
        capture("day-add-entry-use-only")
    }
}
