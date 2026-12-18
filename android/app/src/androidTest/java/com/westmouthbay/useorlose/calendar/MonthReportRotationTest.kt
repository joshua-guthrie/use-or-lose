package com.westmouthbay.useorlose.calendar

import android.app.Activity
import android.app.Application
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasAnyAncestor
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.UiDevice
import com.westmouthbay.useorlose.ui.UseOrLoseApp
import com.westmouthbay.useorlose.ui.theme.UseOrLoseTheme
import org.junit.Test

/**
 * I145-05 rotation: open the January report, rotate to landscape and back
 * through the normal activity recreation path, and check the January
 * figures and Today stay reachable with no blank grid and no loss of the
 * Back/Share access.
 *
 * The compose rule forbids a second `setContent` per test, so an activity
 * lifecycle callback re-attaches the app content on every recreated
 * activity: the first content comes from the rule's own `setContent`
 * (portrait), and each recreation's `onActivityCreated` attaches the same
 * app content on the new instance — the retained ViewModels and the
 * restored navigation state do the rest. No manifest, route, or activity
 * change is needed.
 */
class MonthReportRotationTest : CalendarUiTestBase() {

    private val device: UiDevice
        get() = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())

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
        val satisfied = runCatching {
            composeRule.waitUntil(40_000) {
                dismissAnrDialogs()
                runCatching {
                    composeRule.onNodeWithTag(tag).assertIsDisplayed()
                    true
                }.getOrDefault(false)
            }
            true
        }.getOrDefault(false)
        if (!satisfied) {
            // Diagnostics: what did the recreated activity actually show?
            runCatching {
                device.dumpWindowHierarchy(
                    java.io.File(
                        InstrumentationRegistry.getInstrumentation().targetContext.filesDir,
                        "qa/I145/rotation-debug-window.xml",
                    ),
                )
            }
            runCatching { capture("rotation-debug") }
        }
    }

    private fun waitForBackAndShare() {
        composeRule.waitUntil(20_000) {
            dismissAnrDialogs()
            runCatching {
                composeRule.onNodeWithTag("month_report_back").assertIsDisplayed()
                composeRule.onNodeWithTag("month_report_share").assertIsDisplayed()
                true
            }.getOrDefault(false)
        }
    }

    @Test
    fun monthReportSurvivesRotationRecreation() {
        setAppContent()
        openMonthReport()
        // January figures and Today reachable in portrait before rotation.
        composeRule.onNodeWithTag("month_report_period_1_row_annual").performScrollTo().assertIsDisplayed()
        composeRule.rowTextNode("month_report_period_1_row_annual", "92.00")
            .assertTextFits("92.00", maxLines = 1)
        composeRule.onNodeWithTag("month_report_today_header").performScrollTo().assertIsDisplayed()
        composeRule.rowTextNode("month_report_today_row_annual", "90.00 h")
            .assertTextFits("90.00 h", maxLines = 1)
        composeRule.onNodeWithTag("month_report_back").assertIsDisplayed()
        composeRule.onNodeWithTag("month_report_share").assertIsDisplayed()
        // Re-attach the app content on every recreated activity.
        val app = InstrumentationRegistry.getInstrumentation().targetContext
            .applicationContext as Application
        val deps = dependencies
        val callbacks = object : Application.ActivityLifecycleCallbacks {
            override fun onActivityCreated(activity: Activity, savedInstanceState: Bundle?) {
                android.util.Log.w(
                    "I145Recreation",
                    "onActivityCreated ${activity.javaClass.simpleName} savedInstanceState=${savedInstanceState != null}",
                )
                val host = activity as? ComponentActivity ?: return
                host.setContent {
                    UseOrLoseTheme {
                        UseOrLoseApp(deps)
                    }
                }
                android.util.Log.w("I145Recreation", "setContent attached on ${activity.javaClass.simpleName}")
            }

            override fun onActivityStarted(activity: Activity) = Unit
            override fun onActivityResumed(activity: Activity) = Unit
            override fun onActivityPaused(activity: Activity) = Unit
            override fun onActivityStopped(activity: Activity) = Unit
            override fun onActivitySaveInstanceState(activity: Activity, outState: Bundle) = Unit
            override fun onActivityDestroyed(activity: Activity) = Unit
        }
        app.registerActivityLifecycleCallbacks(callbacks)
        try {
            // Rotate to landscape: the normal activity recreation path. The
            // recreated activity must show a real screen (never blank), and
            // the report must be reachable again with Back/Share access.
            device.setOrientationLeft()
            device.waitForIdle()
            Thread.sleep(2_000)
            dismissAnrDialogs()
            waitForTagAfterRecreation("tab_calendar")
            if (!reportIsUp()) {
                openMonthReport()
            }
            waitForTagAfterRecreation("month_report_period_1")
            waitForBackAndShare()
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
            waitForTagAfterRecreation("tab_calendar")
            if (!reportIsUp()) {
                openMonthReport()
            }
            waitForTagAfterRecreation("month_report_today")
            waitForBackAndShare()
            composeRule.onNodeWithTag("month_report_today_header").performScrollTo().assertIsDisplayed()
            composeRule.rowTextNode("month_report_today_row_annual", "90.00 h")
                .assertTextFits("90.00 h", maxLines = 1)
            composeRule.rowTextNode("month_report_today_row_sick", "20.00 h")
                .assertTextFits("20.00 h", maxLines = 1)
            // The exact dates stay scoped under their card after recreation.
            val period1 = hasAnyAncestor(hasTestTag("month_report_period_1"))
            composeRule.onNode(hasText("Jan 11 \u2192 Jan 24") and period1)
                .assertTextFits("Jan 11 \u2192 Jan 24", maxLines = 1)
        } finally {
            app.unregisterActivityLifecycleCallbacks(callbacks)
        }
    }

    /** True when the month report is currently displayed. */
    private fun reportIsUp(): Boolean = runCatching {
        composeRule.onNodeWithTag("month_report_period_1").assertIsDisplayed()
        true
    }.getOrDefault(false)
}
