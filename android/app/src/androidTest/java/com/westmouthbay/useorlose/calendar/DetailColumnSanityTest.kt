package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.layout.width
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreRead
import com.westmouthbay.useorlose.core.ValidationIssue
import com.westmouthbay.useorlose.core.ValidationResult
import com.westmouthbay.useorlose.core.YearValidation
import com.westmouthbay.useorlose.storage.StorageSnapshot
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

/**
 * I136 text-column sanity for the day-route pill rows (A09/A10) and the
 * Check-data issue rows (A16). The day rows are untagged production pills,
 * so the cases assert the real text layout of each label and value and that
 * the two cells do not overlap.
 */
@ColumnSanity
class DetailColumnSanityTest : CalendarUiTestBase() {

    private fun openDay(dayTag: String) {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag(dayTag).performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText(
                if (dayTag == "calendar_day_2026-01-01") "Holiday" else "Annual leave",
            ).fetchSemanticsNodes().isNotEmpty()
        }
    }

    /** A09: a day event with a real value (holiday with its name). */
    @Test
    fun holidayEventRowFitsItsName() {
        openDay("calendar_day_2026-01-01")
        composeRule.exactTextNode("Holiday").assertTextFits("Holiday", maxLines = 1)
        composeRule.exactTextNode("New Year's Day").assertTextFits("New Year's Day", maxLines = 1)
        assertCellsDoNotOverlap(
            composeRule.exactTextNode("Holiday"),
            composeRule.exactTextNode("New Year's Day"),
            "holiday event row",
        )
    }

    /** A10: a day activity row with a full category name and hours/direction. */
    @Test
    fun activityRowFitsCategoryAndValue() {
        openDay("calendar_day_2026-01-16")
        composeRule.exactTextNode("Annual leave").assertTextFits("Annual leave", maxLines = 1)
        composeRule.exactTextNode("2.00 h used").assertTextFits("2.00 h used", maxLines = 1)
        assertCellsDoNotOverlap(
            composeRule.exactTextNode("Annual leave"),
            composeRule.exactTextNode("2.00 h used"),
            "day activity row",
        )
    }

    /**
     * Negative control: the same assertion must REJECT a deliberately
     * undersized one-line cell, proving it catches the clipped-column bug.
     */
    @Test
    fun assertionRejectsADeliberatelyClippedCell() {
        composeRule.setContent {
            com.westmouthbay.useorlose.ui.theme.UseOrLoseTheme {
                androidx.compose.foundation.layout.Box(
                    modifier = androidx.compose.ui.Modifier.width(60.dp),
                ) {
                    androidx.compose.material3.Text(
                        text = "Administrative leave",
                        maxLines = 1,
                        softWrap = false,
                        overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis,
                    )
                }
            }
        }
        try {
            composeRule.exactTextNode("Administrative leave")
                .assertTextFits("Administrative leave", maxLines = 1)
            fail("the assertion must reject a deliberately clipped cell")
        } catch (expected: AssertionError) {
            assertTrue(
                "caught the wrong failure: ${expected.message}",
                expected.message.orEmpty().contains("Administrative leave"),
            )
        }
    }

    /** A16: Check-data issue rows — weighted path and intrinsic message. */
    @Test
    fun checkDataIssueRowFitsPathAndMessage() {
        val context = androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext
        dependencies = AppDependenciesCompat.fakeWithValidation(
            context = context,
            validation = ValidationResult(
                listOf(
                    YearValidation(
                        year = 2026,
                        ok = false,
                        issues = listOf(
                            ValidationIssue(
                                code = "NEEDS_REVIEW",
                                path = "leave_years/2026.json",
                                message = "A record in the selected leave year needs review before this report is available.",
                            ),
                        ),
                    ),
                ),
            ),
        )
        setAppContent()
        waitForBalanceCard()
        openSettingsFromMenu()
        composeRule.onNodeWithTag("settings_data_check").performScrollTo().performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("data_check_run").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("data_check_run").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("leave_years/2026.json").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.exactTextNode("leave_years/2026.json")
            .assertTextFits("leave_years/2026.json", maxLines = 2)
        val message = "A record in the selected leave year needs review before this report is available."
        composeRule.exactTextNode(message).assertTextFits(message, maxLines = 6)
        assertCellsDoNotOverlap(
            composeRule.exactTextNode("leave_years/2026.json"),
            composeRule.exactTextNode(message),
            "check-data issue row",
        )
    }
}

/**
 * Build [AppDependencies] with the real store but a bridge whose
 * [CoreRead.validate] returns a pinned failing result (A16). Every other
 * bridge call delegates to the established
 * [BalanceLayoutTest.LayoutBridge] no-op implementation.
 */
private object AppDependenciesCompat {
    fun fakeWithValidation(context: android.content.Context, validation: ValidationResult): AppDependencies {
        val store = com.westmouthbay.useorlose.storage.StoreCoordinator(
            com.westmouthbay.useorlose.storage.StorePaths.forContext(context),
        )
        return AppDependencies(
            bridge = object : CoreRead by BalanceLayoutTest.LayoutBridge() {
                override suspend fun validate(snapshot: StorageSnapshot): ValidationResult = validation
            },
            store = store,
            timeSource = CalendarDeveloperConfig.fixtureTimeSource,
            displaySettings = CalendarDisplaySettings(),
            appContext = context,
            displayPrefs = DisplayPrefsStore(context),
        )
    }
}
