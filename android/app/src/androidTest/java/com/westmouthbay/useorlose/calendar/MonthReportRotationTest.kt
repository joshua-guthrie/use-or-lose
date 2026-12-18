package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.hasAnyAncestor
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.UiDevice
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreBridge
import com.westmouthbay.useorlose.storage.DeveloperFixture
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.runBlocking
import org.junit.Before
import org.junit.Rule
import org.junit.Test

/**
 * I145-05 rotation: open the January report, rotate to landscape and back
 * through the normal activity recreation path, and check the January
 * figures and Today stay reachable with no blank grid and no loss of the
 * Back/Share access. The host activity sets the app content in `onCreate`
 * (see [MonthReportRotationHostActivity]), so the recreated activity
 * re-attaches the content itself — the compose rule's one-shot `setContent`
 * cannot survive the recreation.
 */
class MonthReportRotationTest {

    @get:Rule
    val composeRule = createAndroidComposeRule<MonthReportRotationHostActivity>()

    private lateinit var dependencies: AppDependencies

    private val device: UiDevice
        get() = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())

    @Before
    fun setUp() {
        dismissAnrDialogs()
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        InstrumentationRegistry.getInstrumentation().runOnMainSync {
            if (!Python.isStarted()) {
                Python.start(AndroidPlatform(context))
            }
        }
        StorePaths.forContext(context).deleteRecursively()
        runBlocking {
            DeveloperFixture.importNamedAssets(
                InstrumentationRegistry.getInstrumentation().context,
                StoreCoordinator(StorePaths.forContext(context)),
                CalendarDeveloperConfig.calendarFixtureAssets,
                "",
            )
        }
        dependencies = AppDependencies(
            bridge = CoreBridge(Python.getInstance()),
            store = StoreCoordinator(StorePaths.forContext(context)),
            timeSource = CalendarDeveloperConfig.fixtureTimeSource,
            displaySettings = CalendarDisplaySettings(),
            appContext = context,
            displayPrefs = DisplayPrefsStore(context),
        )
        MonthReportRotationHostActivity.dependencies = dependencies
    }

    private fun dismissAnrDialogs() {
        val wait = device.findObject(androidx.test.uiautomator.By.text("Wait"))
        if (wait != null) {
            runCatching { wait.click() }
        }
    }

    private fun waitForBalanceCard() {
        dismissAnrDialogs()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithText("90.00 h").fetchSemanticsNodes().isNotEmpty()
        }
    }

    private fun openMonthReport() {
        waitForBalanceCard()
        composeRule.onNodeWithTag("tab_reports").performClick()
        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("reports_month_report").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("reports_month_report").performScrollTo().performClick()
        composeRule.waitUntil(15_000) {
            composeRule.onAllNodesWithTag("month_report_period_1").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithTag("month_report_period_1").assertIsDisplayed()
    }

    private fun waitForTagAfterRecreation(tag: String) {
        composeRule.waitUntil(40_000) {
            dismissAnrDialogs()
            runCatching {
                composeRule.onAllNodesWithTag(tag).fetchSemanticsNodes().isNotEmpty()
            }.getOrDefault(false)
        }
    }

    @Test
    fun monthReportSurvivesRotationRecreation() {
        openMonthReport()
        // January figures and Today reachable in portrait before rotation.
        composeRule.onNodeWithTag("month_report_period_1_row_annual").performScrollTo().assertIsDisplayed()
        composeRule.rowTextNode("month_report_period_1_row_annual", "92.00")
            .assertTextFits("92.00", maxLines = 1)
        composeRule.onNodeWithTag("month_report_today_header").performScrollTo().assertIsDisplayed()
        composeRule.rowTextNode("month_report_today_row_annual", "90.00 h")
            .assertTextFits("90.00 h", maxLines = 1)
        // Rotate to landscape: the normal activity recreation path.
        device.setOrientationLeft()
        device.waitForIdle()
        Thread.sleep(2_000)
        dismissAnrDialogs()
        waitForTagAfterRecreation("month_report_period_1")
        // No blank grid, and Back/Share stay reachable in landscape.
        composeRule.onNodeWithTag("month_report_back").assertIsDisplayed()
        composeRule.onNodeWithTag("month_report_share").assertIsDisplayed()
        composeRule.onNodeWithTag("month_report_period_1_row_annual").performScrollTo().assertIsDisplayed()
        composeRule.rowTextNode("month_report_period_1_row_annual", "92.00")
            .assertTextFits("92.00", maxLines = 1)
        composeRule.onNodeWithTag("month_report_today_header").performScrollTo().assertIsDisplayed()
        composeRule.rowTextNode("month_report_today_row_annual", "90.00 h")
            .assertTextFits("90.00 h", maxLines = 1)
        // Rotate back to portrait through recreation once more.
        device.setOrientationNatural()
        device.waitForIdle()
        Thread.sleep(2_000)
        dismissAnrDialogs()
        waitForTagAfterRecreation("month_report_today")
        composeRule.onNodeWithTag("month_report_back").assertIsDisplayed()
        composeRule.onNodeWithTag("month_report_share").assertIsDisplayed()
        composeRule.onNodeWithTag("month_report_today_header").performScrollTo().assertIsDisplayed()
        composeRule.rowTextNode("month_report_today_row_annual", "90.00 h")
            .assertTextFits("90.00 h", maxLines = 1)
        composeRule.rowTextNode("month_report_today_row_sick", "20.00 h")
            .assertTextFits("20.00 h", maxLines = 1)
        // The exact dates stay scoped under their card after recreation.
        val period1 = hasAnyAncestor(hasTestTag("month_report_period_1"))
        composeRule.onNode(hasText("Jan 11 \u2192 Jan 24") and period1)
            .assertTextFits("Jan 11 \u2192 Jan 24", maxLines = 1)
    }
}
